"""Stage 2: groundability guard. Every topic and capability the brief asks for is checked against the
documents BEFORE anything is generated. Model verdicts must come with a quote that we verify exists;
a 'supported' verdict without a real quote is downgraded."""
from __future__ import annotations

import re
from typing import Any

from .config import load_prompt
from .docs import Document
from .llm import LLM
from .retrieval import BM25Index, chunk_document
from .textmatch import content_tokens, overlap_ratio, quote_in
from .tools import REGISTRY

# Capabilities that need a system the factory cannot give the agent (actions, private records, prediction).
ACTION_HINTS = (
    r"\bbook (a|the|my|leave|travel|flight|hotel)", r"\bsend (an? )?(email|message|request)", r"\bupdate (my|their|employee)",
    r"\bchange (my|their)", r"\b(individual|personal|employee'?s?|my|their) (salary|salaries|payslip|pay slip|leave balance|records?)\b",
    r"\b(remaining|current|outstanding|available|individual|personal|my|their|employee'?s?) (\w+ )?balances?\b",
    r"\bsalary (details|information|info|breakdown|slip)\b", r"\b(his|her|their|my) (\w+ )?(history|records|data)\b",
    r"\bstatus of (my|their|a specific)\b", r"\btrack (my|their|the) (order|claim|request|shipment)\b",
    r"\bpayroll (data|details|records|system)", r"\bsalary details\b", r"\bpredict", r"\bplace (an? )?order",
    r"\braise (a|the) (po|purchase order)", r"\bsubmit (a|the|my) (claim|request|application) (for|on behalf)",
)


def _dedupe_topics(topics: list[str]) -> list[str]:
    """Shortest phrasing first; drop any topic that contains (or is contained by) one already kept."""
    out: list[str] = []
    for t in sorted(dict.fromkeys(topics), key=lambda x: len(x.split())):
        if not any(overlap_ratio(t, o) >= 0.75 or overlap_ratio(o, t) >= 0.75 for o in out):
            out.append(t)
    return out


PERSONAL_RE = re.compile(r"\b(balances?|salary|salaries|payslips?|pay slips?|order status|claim status|status of (my|an?|the) (order|claim|request))\b")

STYLE_RE = re.compile(
    r"^(be|is|are|should be|stay|remain|always|never|keep|use|sound|respond|answer in|reply|cite|say|state|mention|tell (them|users) which)\b"
    r"|\b(friendly|polite|precise|concise|professional|tone|style|formal|informal|cite|citation|which policy|source of the answer)\b", re.I)


def is_style(capability: str) -> bool:
    """Tone/format wishes ('be friendly but precise', 'always say which policy') are not topics to ground."""
    return bool(STYLE_RE.search(capability.strip())) and len(capability.split()) <= 12


def _tool_for(topic: str) -> str | None:
    low = topic.lower()
    for name, spec in REGISTRY.items():
        if name == "csv_lookup":
            continue  # csv data is document evidence, checked via retrieval
        if any(term in low for term in spec.evidence_terms):
            return name
    return None


def _validate(obj: Any) -> dict[str, str]:
    v = str(obj.get("verdict", "")).lower().strip()
    if v not in {"supported", "partial", "unsupported"}:
        raise ValueError("verdict must be supported, partial or unsupported")
    return {"verdict": v, "quote": str(obj.get("quote", "")).strip(), "reason": str(obj.get("reason", "")).strip()}


def check_groundability(llm: LLM, req: dict[str, Any], docs: list[Document], log=print) -> dict[str, Any]:
    chunks = [c for d in docs for c in chunk_document(d, 160, 30, rows_per_chunk=3)]
    index = BM25Index(chunks)
    style = [c for c in req.get("requested_capabilities", []) + req["must_answer_topics"] if is_style(c)]
    if style:
        req["requested_capabilities"] = [c for c in req["requested_capabilities"] if c not in style]
        req["must_answer_topics"] = [c for c in req["must_answer_topics"] if c not in style] or req["must_answer_topics"]
        req["style_requirements"] = style
        log(f"guard: {len(style)} style/format wish(es) moved out of topics: {style}")
    topics = _dedupe_topics(req["must_answer_topics"] + req.get("requested_capabilities", []))
    results, flags = [], []
    csv_cols = " ".join(re.sub(r"_no\b", " number", c).replace("_", " ").replace("qty", "quantity")
                        for d in docs if d.kind == "csv" for c in d.columns)
    csv_cols += " price prices cost costs part parts" if csv_cols else ""
    for topic in topics:
        low = topic.lower()
        hits = index.search(topic, top_k=5)
        excerpt_text = "\n\n".join(c.render(f"E{i+1}") for i, (c, _) in enumerate(hits))
        coverage = 0.0
        if hits:
            topic_toks = content_tokens(topic)
            hit_toks = set().union(*(content_tokens(c.text + " " + c.heading) for c, _ in hits))
            coverage = len(topic_toks & hit_toks) / len(topic_toks) if topic_toks else 0.0
        entry: dict[str, Any] = {"topic": topic, "coverage": round(coverage, 2), "evidence_doc": None}

        m = next((re.search(h, low) for h in ACTION_HINTS if re.search(h, low)), None)
        action = m.group(0) if m else None
        tool = _tool_for(topic)
        if action:
            entry.update(verdict="unsupported", method="deterministic",
                         reason=f"needs an action or a private system ('{action}'), which no document or registry tool provides")
        elif not hits:
            entry.update(verdict="unsupported", method="deterministic", reason="no passage in any document matches this topic")
        else:
            j = llm.json(load_prompt("guard_topic"), f"TOPIC: {topic}\n\nEXCERPTS:\n{excerpt_text}", stage="guard", validate=_validate)
            verdict, method = j["verdict"], "llm+quote-verified"
            src = next((c for c, _ in hits if j["quote"] and quote_in(j["quote"], c.text + " " + c.heading)), None)
            if verdict in {"supported", "partial"} and not src:
                verdict, method = ("partial" if coverage >= 0.5 else "unsupported"), "llm-quote-not-found-downgraded"
            if verdict == "unsupported" and coverage >= 0.6:
                # most of the topic's words are in the top passages: don't drop it on one model opinion
                verdict, method = "partial", f"lexical-override ({coverage:.0%} of topic words found)"
            ev_doc = src.doc_name if src else None
            if verdict == "supported" and PERSONAL_RE.search(low):
                # Policies can say WHERE a balance/salary/status is shown; they never hold the person's value.
                verdict, method = "partial", "personal-record cap (documents describe the process, not individual values)"
                j["reason"] = ("the documents explain the policy or where to find it, but contain no individual values; "
                               "the agent can point users to the right system but must not state a figure")
            if verdict != "supported" and csv_cols and overlap_ratio(topic, csv_cols) >= 0.99:
                verdict, method = "supported", "csv-schema (topic matches table columns)"
                ev_doc = next(d.name for d in docs if d.kind == "csv")
            entry.update(verdict=verdict, method=method, reason=j["reason"], quote=j["quote"] if src else "", evidence_doc=ev_doc)
        if entry["verdict"] == "unsupported" and tool and not action:
            entry.update(verdict="tool", method="registry", reason=f"answerable with the '{tool}' tool rather than documents")
        results.append(entry)
        log(f"guard: {topic!r} -> {entry['verdict']} ({entry['method']})")

    for e in results:
        if e["verdict"] == "unsupported":
            flags.append(f"'{e['topic']}' is requested but the documents cannot support it: {e['reason']}. "
                         "The agent will be told to decline it instead of guessing.")
        elif e["verdict"] == "partial":
            flags.append(f"'{e['topic']}' is only partly covered by the documents; answers will be limited to what is written.")

    # Apply the guard: unsupported topics move from must-answer to must-refuse.
    unsupported = {e["topic"] for e in results if e["verdict"] == "unsupported"}
    def blocked(t: str) -> bool:
        # blocked only if the unsupported topic is (mostly) contained in t - "leave balance" blocks
        # "tell staff their leave balance" but not the broader, supported topic "leave"
        return any(overlap_ratio(u, t) >= 0.75 for u in unsupported)

    req["must_answer_topics"] = [t for t in req["must_answer_topics"] if not blocked(t)] or req["must_answer_topics"][:1]
    req["requested_capabilities_supported"] = [c for c in req.get("requested_capabilities", []) if not blocked(c)]
    for t in sorted(unsupported):
        if not any(overlap_ratio(t, r) >= 0.75 for r in req["must_refuse_topics"]):
            req["must_refuse_topics"].append(f"{t} (not covered by the documents)")
    if unsupported:
        req["scope"] = (req["scope"].rstrip() + " Out of scope after the groundability check (the documents cannot support it): "
                        + "; ".join(sorted(unsupported)) + ".")
    req["groundability"] = {"topics": results, "flags": flags,
                            "summary": {v: sum(1 for e in results if e["verdict"] == v) for v in ("supported", "partial", "tool", "unsupported")}}
    return req
