"""The tool registry the factory chooses from. Each tool states plainly when it is (and is not) needed."""
from __future__ import annotations

import ast
import datetime as dt
import operator
import os
import re
from dataclasses import dataclass
from typing import Any, Callable

import httpx

from .docs import Document
from .retrieval import tokenize


@dataclass
class ToolSpec:
    name: str
    description: str
    args: dict[str, str]
    needed_when: str
    not_needed_when: str
    evidence_terms: tuple[str, ...]  # deterministic hints in the brief/requirements
    requires_csv: bool = False

    def card(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "args": self.args,
                "needed_when": self.needed_when, "not_needed_when": self.not_needed_when}


REGISTRY: dict[str, ToolSpec] = {
    "csv_lookup": ToolSpec(
        "csv_lookup",
        "Look up rows in the agent's CSV tables (catalogues, price lists, rosters) by keyword or exact id.",
        {"query": "keywords or an exact id to search for", "column": "optional column name to restrict the match"},
        "the knowledge folder contains CSV tables AND users will ask for specific records, prices, quantities or ids from them",
        "there are no CSV files, or the agent only answers narrative policy questions",
        ("catalog", "catalogue", "part", "spares", "sku", "price list", "inventory", "stock", "record", "table", "lookup", "look up", "csv"),
        requires_csv=True,
    ),
    "calculator": ToolSpec(
        "calculator",
        "Evaluate an arithmetic expression exactly, e.g. '12 * 349.5 * (1 - 0.05)'.",
        {"expression": "arithmetic using numbers, + - * / ** ( ) and %"},
        "users will ask for totals, costs for a quantity, sums, differences, percentages or other arithmetic",
        "answers are quoted directly from documents and never need computing",
        ("total", "calculate", "compute", "cost of", "sum", "multiply", "how much would", "quantity", "percentage", "convert", "estimate cost", "order value"),
    ),
    "weather": ToolSpec(
        "weather",
        "Current weather and 3-day forecast for a named place (open-meteo, no key).",
        {"location": "city or port name"},
        "the brief explicitly involves weather, sea or port conditions, forecasts or temperature",
        "the brief has nothing to do with weather (HR, procurement, policy, finance ...)",
        ("weather", "forecast", "wind", "rain", "temperature", "sea state", "storm", "port conditions"),
    ),
    "current_date": ToolSpec(
        "current_date",
        "Today's date and weekday.",
        {},
        "answers depend on today's date: deadlines, expiry, validity windows, 'is it still valid', days remaining, due dates",
        "no answer depends on what day it is today",
        ("today", "still valid", "expired", "expiry", "deadline", "due date", "days left", "days remaining", "current date", "validity", "valid until"),
    ),
}


# ----------------------------------------------------------------- implementations
_OPS: dict[type, Callable[..., Any]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.FloorDiv: operator.floordiv,
}


def safe_eval(expr: str) -> float:
    expr = expr.replace(",", "").replace("x", "*").replace("×", "*").replace("$", "")
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", expr)
    node = ast.parse(expr, mode="eval").body

    def ev(n: ast.AST) -> float:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            if isinstance(n.op, ast.Pow) and abs(ev(n.right)) > 10:
                raise ValueError("exponent too large")
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError(f"unsupported expression element: {ast.dump(n)[:40]}")

    return ev(node)


def fmt_num(x: float) -> str:
    if abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}"
    return f"{x:,.2f}"


class ToolBox:
    """Executes the tools attached to one agent definition."""

    def __init__(self, names: list[str], docs: list[Document]):
        self.names = [n for n in names if n in REGISTRY]
        self.tables = [d for d in docs if d.kind == "csv"]

    def specs(self) -> list[dict[str, Any]]:
        return [REGISTRY[n].card() for n in self.names]

    def run(self, name: str, args: dict[str, Any]) -> str:
        if name not in self.names:
            return f"ERROR: tool '{name}' is not attached to this agent"
        try:
            return getattr(self, f"_t_{name}")(**{k: v for k, v in (args or {}).items() if isinstance(k, str)})
        except TypeError as e:
            return f"ERROR: bad arguments for {name}: {e}"
        except Exception as e:  # noqa: BLE001 - tool errors are returned to the model, never raised
            return f"ERROR: {name} failed: {e}"

    def _t_calculator(self, expression: str = "", **_: Any) -> str:
        val = safe_eval(str(expression))
        return f"{expression} = {fmt_num(val)}"

    def _t_current_date(self, **_: Any) -> str:
        pinned = os.environ.get("FORGE_TODAY")
        today = dt.date.fromisoformat(pinned) if pinned else dt.date.today()
        return f"Today is {today.isoformat()} ({today.strftime('%A')})."

    def _t_csv_lookup(self, query: str = "", column: str | None = None, **_: Any) -> str:
        q = str(query).strip()
        if not q:
            return "ERROR: empty query"
        q_low = q.lower()
        q_toks = set(tokenize(q))
        hits: list[tuple[float, str, dict[str, str]]] = []
        for t in self.tables:
            cols = [c for c in t.columns if column and c.lower() == str(column).lower()] or t.columns
            for row in t.rows:
                vals = [row.get(c, "") for c in cols]
                score = 0.0
                for v in vals:
                    if v and v.lower() == q_low:
                        score += 10  # exact id / value match
                    elif v and len(q_low) >= 4 and q_low in v.lower():
                        score += 4
                row_toks = set(tokenize(" ".join(vals)))
                if q_toks:
                    score += 3 * len(q_toks & row_toks) / len(q_toks)
                if score > 0.9:
                    hits.append((score, t.name, row))
        hits.sort(key=lambda h: h[0], reverse=True)
        if not hits:
            return f"No rows match '{q}'."
        lines = [f"{name}: " + "; ".join(f"{k}={v}" for k, v in row.items()) for _, name, row in hits[:5]]
        return f"{len(hits)} matching row(s); top {min(5, len(hits))}:\n" + "\n".join(lines)

    def _t_weather(self, location: str = "", **_: Any) -> str:
        with httpx.Client(timeout=15) as c:
            g = c.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": location, "count": 1}).json()
            if not g.get("results"):
                return f"Unknown location '{location}'."
            r = g["results"][0]
            f = c.get(
                "https://api.open-meteo.com/v1/forecast",
                params={"latitude": r["latitude"], "longitude": r["longitude"], "current": "temperature_2m,wind_speed_10m",
                        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max", "forecast_days": 3, "timezone": "auto"},
            ).json()
        cur = f.get("current", {})
        d = f.get("daily", {})
        days = [f"{d['time'][i]}: {d['temperature_2m_min'][i]}-{d['temperature_2m_max'][i]}C, rain {d['precipitation_sum'][i]}mm, wind max {d['wind_speed_10m_max'][i]}km/h" for i in range(len(d.get("time", [])))]
        return f"{r['name']}, {r.get('country','')}: now {cur.get('temperature_2m')}C, wind {cur.get('wind_speed_10m')}km/h. " + " | ".join(days)
