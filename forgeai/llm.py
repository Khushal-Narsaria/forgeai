"""Thin LLM client for Ollama or any OpenAI-compatible endpoint.

Everything the factory does goes through here, so this is where we:
  * count tokens per stage (for the budget and the report),
  * cache deterministic calls on disk (re-runs are cheap and reproducible),
  * force and repair JSON, retrying with the parse error fed back to the model.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable

import httpx

from .config import Settings


class BudgetExceeded(RuntimeError):
    pass


class LLMError(RuntimeError):
    pass


class Usage:
    def __init__(self, max_tokens: int, max_minutes: float):
        self.max_tokens = max_tokens
        self.max_seconds = max_minutes * 60
        self.started = time.time()
        self.by_stage: dict[str, dict[str, float]] = defaultdict(lambda: {"calls": 0, "prompt": 0, "completion": 0, "seconds": 0.0, "cached": 0})
        self._lock = threading.Lock()

    @property
    def total_tokens(self) -> int:
        return int(sum(s["prompt"] + s["completion"] for s in self.by_stage.values()))

    @property
    def elapsed(self) -> float:
        return time.time() - self.started

    def add(self, stage: str, prompt: int, completion: int, seconds: float, cached: bool) -> None:
        with self._lock:
            s = self.by_stage[stage]
            s["calls"] += 1
            s["prompt"] += prompt
            s["completion"] += completion
            s["seconds"] += seconds
            s["cached"] += int(cached)

    def check(self) -> None:
        if self.total_tokens > self.max_tokens:
            raise BudgetExceeded(f"token budget exhausted ({self.total_tokens} > {self.max_tokens})")
        if self.elapsed > self.max_seconds:
            raise BudgetExceeded(f"time budget exhausted ({self.elapsed/60:.1f} min)")

    def snapshot(self) -> dict[str, Any]:
        return {
            "total_tokens": self.total_tokens,
            "elapsed_s": round(self.elapsed, 1),
            "by_stage": {k: {kk: round(vv, 1) for kk, vv in v.items()} for k, v in self.by_stage.items()},
        }


def extract_json(text: str) -> Any:
    """Parse the first JSON object/array in text. Small models love to wrap JSON in prose or fences."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start = text.find(open_c)
        while start != -1:
            depth, in_str, esc = 0, False, False
            for i in range(start, len(text)):
                ch = text[i]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                    continue
                if ch == '"':
                    in_str = True
                elif ch == open_c:
                    depth += 1
                elif ch == close_c:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start : i + 1])
                        except json.JSONDecodeError:
                            break
            start = text.find(open_c, start + 1)
    raise ValueError("no JSON object found in model output")


class LLM:
    def __init__(self, settings: Settings, usage: Usage | None = None, model: str | None = None):
        self.s = settings
        self.model = model or settings.model
        self.usage = usage or Usage(settings.max_tokens, settings.max_minutes)
        self._client = httpx.Client(timeout=settings.timeout_s)
        if settings.use_cache:
            settings.cache_dir.mkdir(parents=True, exist_ok=True)

    def with_model(self, model: str) -> "LLM":
        other = LLM(self.s, self.usage, model)
        return other

    # ---------------------------------------------------------------- core call
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        stage: str = "misc",
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int = 800,
        seed: int | None = None,
    ) -> str:
        self.usage.check()
        seed = self.s.seed if seed is None else seed
        key_src = json.dumps([self.s.provider, self.model, messages, json_mode, temperature, max_tokens, seed], sort_keys=True)
        key = hashlib.sha256(key_src.encode()).hexdigest()
        cache_file: Path = self.s.cache_dir / f"{key}.json"
        if self.s.use_cache and cache_file.exists():
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            self.usage.add(stage, data.get("p", 0), data.get("c", 0), 0.0, True)
            return data["text"]

        t0 = time.time()
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                text, p, c = self._call(messages, json_mode, temperature, max_tokens, seed)
                break
            except (httpx.HTTPError, KeyError) as e:  # transient: model loading, timeouts
                last_err = e
                time.sleep(2 * (attempt + 1))
        else:
            raise LLMError(f"LLM call failed after retries: {last_err}")
        dt = time.time() - t0
        self.usage.add(stage, p, c, dt, False)
        if self.s.use_cache:
            cache_file.write_text(json.dumps({"text": text, "p": p, "c": c}), encoding="utf-8")
        return text

    def _call(self, messages, json_mode, temperature, max_tokens, seed) -> tuple[str, int, int]:
        if self.s.provider == "ollama":
            body: dict[str, Any] = {
                "model": self.model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": temperature, "num_ctx": self.s.num_ctx, "num_predict": max_tokens, "seed": seed},
            }
            if json_mode:
                body["format"] = "json"
            r = self._client.post(f"{self.s.base_url.rstrip('/')}/api/chat", json=body)
            r.raise_for_status()
            d = r.json()
            return d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0)
        # OpenAI-compatible
        body = {"model": self.model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens, "seed": seed}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.s.api_key}"} if self.s.api_key else {}
        r = self._client.post(f"{self.s.base_url.rstrip('/')}/chat/completions", json=body, headers=headers)
        r.raise_for_status()
        d = r.json()
        u = d.get("usage", {})
        return d["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0)

    # ---------------------------------------------------------------- JSON helper
    def json(
        self,
        system: str,
        user: str,
        *,
        stage: str,
        validate: Callable[[Any], Any] | None = None,
        retries: int = 2,
        temperature: float = 0.0,
        max_tokens: int = 900,
        seed: int | None = None,
    ) -> Any:
        """Ask for JSON; on parse/validation failure, show the model its error and retry."""
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        err = ""
        for attempt in range(retries + 1):
            raw = self.chat(
                messages, stage=stage, json_mode=True, temperature=temperature if attempt == 0 else 0.3,
                max_tokens=max_tokens, seed=(seed if seed is not None else self.s.seed) + attempt,
            )
            try:
                obj = extract_json(raw)
                return validate(obj) if validate else obj
            except Exception as e:  # noqa: BLE001 - we want every validation failure here
                err = str(e)
                messages = messages[:2] + [
                    {"role": "assistant", "content": raw[:1500]},
                    {"role": "user", "content": f"That output was rejected: {err}. Reply again with ONLY valid JSON matching the requested shape."},
                ]
        raise LLMError(f"[{stage}] could not get valid JSON: {err}")

    def ping(self) -> bool:
        try:
            if self.s.provider == "ollama":
                r = self._client.get(f"{self.s.base_url.rstrip('/')}/api/tags", timeout=5)
                return r.status_code == 200
            return True
        except httpx.HTTPError:
            return False
