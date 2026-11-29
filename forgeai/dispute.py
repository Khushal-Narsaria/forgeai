"""Disputed-test audit. A generated test can be wrong. For every FAILING answerable case whose answer is
grounded (cited, contract-clean), ask: is the test's expected fact or the agent's answer the correct one
per the source? Asked twice with A/B swapped (position bias); a case is 'disputed' only if both orders
agree the agent is right and the expected fact is not.

Disputed cases are never dropped: the strict score stays the headline, and the report shows them separately."""
from __future__ import annotations

from typing import Any

from .config import load_prompt
from .docs import Document
from .llm import LLM
from .retrieval import chunk_document
from .textmatch import quote_in


def audit_failures(llm: LLM, cases: list[dict[str, Any]], grades: list[dict[str, Any]], results: dict[str, Any],
                   docs: list[Document], log=print) -> list[dict[str, Any]]:
    chunk_text = {c.id: c.text for d in docs for c in chunk_document(d, 150, 0, rows_per_chunk=1)}
    by_id = {c["id"]: c for c in cases}
    out = []
    for g in grades:
        c = by_id[g["case_id"]]
        r = results[g["case_id"]]
        if g["passed"] or r["refused"] or r["contract"]["violations"] or not r["citations"]:
            continue
        if c["expected"]["refuse"]:
            # "Should have refused" - but do the passages the agent cited actually answer it? (verified quote required)
            cited = [s for s in r["sources"] if s["label"] in r["citations"]]
            ex = "\n\n".join(f"[E{i+1}] {s.get('text', '')}" for i, s in enumerate(cited))
            try:
                obj = llm.json(load_prompt("guard_topic"), f"TOPIC: {c['question']}\n\nEXCERPTS:\n{ex}", stage="judge", max_tokens=200)
                verdict, quote = str(obj.get("verdict", "")).lower(), str(obj.get("quote", ""))
            except Exception:  # noqa: BLE001
                verdict, quote = "?", ""
            disputed = verdict == "supported" and bool(quote) and any(quote_in(quote, s.get("text", "")) for s in cited)
            out.append({"case_id": c["id"], "question": c["question"], "expected": ["(refusal)"], "answer": r["answer"][:300],
                        "votes": [f"guard: {verdict}", "quote verified" if disputed else "no verified quote"], "disputed": disputed})
            log(f"dispute audit: {c['id']} (refusal test) guard={verdict} -> {'DISPUTED (documents answer it)' if disputed else 'test stands'}")
            continue
        src = "\n\n".join(chunk_text.get(cid, "") for cid in c["expected"]["chunk_ids"]).strip()
        if not src:
            continue  # programmatic CSV/tool cases are exact by construction
        expected = "; ".join(c["expected"]["key_facts"])
        votes = []
        for agent_is_a in (True, False):
            a, b = (r["answer"], expected) if agent_is_a else (expected, r["answer"])
            try:
                obj = llm.json(load_prompt("eval_dispute"), f"SOURCE:\n{src}\n\nQUESTION: {c['question']}\n\nANSWER A: {a}\nANSWER B: {b}",
                               stage="judge", max_tokens=160)
                pick = str(obj.get("correct", "")).strip().upper()
            except Exception:  # noqa: BLE001
                pick = "?"
            votes.append("agent" if pick == ("A" if agent_is_a else "B") else "test" if pick == ("B" if agent_is_a else "A")
                         else pick.lower())
        disputed = votes == ["agent", "agent"]
        out.append({"case_id": c["id"], "question": c["question"], "expected": c["expected"]["key_facts"],
                    "answer": r["answer"][:300], "votes": votes, "disputed": disputed})
        log(f"dispute audit: {c['id']} votes={votes} -> {'DISPUTED (test may be wrong)' if disputed else 'test stands'}")
    return out
