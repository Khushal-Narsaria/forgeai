"""Stage 5: the judge. Deterministic checks first; the LLM judge is only consulted for paraphrased facts,
and only trusted when it passes its own calibration audit.

Defences against known LLM-judge failure modes:
  * position bias    - each fact is graded alone (no pairwise comparison), in BOTH orders (answer-first and
                       fact-first). The qwen2.5:3b judge measurably flips its verdict with the order, so a
                       disagreement is never settled by either vote: only a verified span decides.
  * verbosity bias   - the judge must copy the exact span that states the fact; the span is verified to be in
                       the answer and to carry the fact's numbers. A long answer cannot pass by sheer volume,
                       and unsupported numbers anywhere in it are flagged separately as hallucination.
  * self-preference  - the judge never grades whole answers or compares systems; it answers a narrow
                       entailment question whose 'yes' must be backed by verifiable text. A different judge
                       model can be configured (FORGE_JUDGE_MODEL).
  * judge drift      - an audit runs the judge on known-good / known-bad controls each run. If it scores
                       under 85% it is switched off and grading falls back to deterministic checks only.
"""
from __future__ import annotations

import random
from typing import Any

from .config import load_prompt
from .llm import LLM
from .textmatch import contains_fact, numbers, overlap_ratio, quote_in


class Judge:
    def __init__(self, llm: LLM | None, use_llm: bool = True):
        self.llm = llm
        self.use_llm = use_llm and llm is not None
        self.audit: dict[str, Any] = {}
        self.calls = 0

    # -------------------------------------------------------------- llm fact check
    def _ask(self, answer: str, fact: str, fact_first: bool) -> tuple[bool, str]:
        body = f"FACT: {fact}\nANSWER: {answer}" if fact_first else f"ANSWER: {answer}\nFACT: {fact}"
        self.calls += 1
        obj = self.llm.json(load_prompt("judge_fact"), body + "\n\nDoes the ANSWER state the FACT?", stage="judge", max_tokens=160)  # type: ignore[union-attr]
        v = obj.get("states_fact")
        return (v is True or str(v).lower() == "true"), str(obj.get("span", ""))

    @staticmethod
    def _verified(answer: str, fact: str, said_yes: bool, span: str) -> bool:
        """A 'yes' only counts if its span is really in the answer and carries the fact's numbers."""
        return said_yes and quote_in(span, answer, 0.9) and numbers(fact) <= numbers(span)

    def llm_fact(self, answer: str, fact: str) -> tuple[bool, str]:
        try:
            y1, s1 = self._ask(answer, fact, False)
            y2, s2 = self._ask(answer, fact, True)
        except Exception as e:  # noqa: BLE001
            return False, f"judge error: {e}"[:80]
        v1, v2 = self._verified(answer, fact, y1, s1), self._verified(answer, fact, y2, s2)
        if v1 and v2:
            return True, "llm: yes in both orders, span verified"
        if v1 or v2:
            span = s1 if v1 else s2
            # Order-dependent verdict (position bias): settle it on the evidence, not on either vote.
            if overlap_ratio(fact, span) >= 0.5 or (numbers(fact) and numbers(fact) <= numbers(span)):
                return True, "llm: order-dependent; settled by verified span"
            return False, "llm: order-dependent and span too weak -> rejected"
        if y1 or y2:
            return False, "llm: yes, but span not in answer or missing the fact's numbers -> rejected"
        return False, "llm: no"

    def fact(self, answer: str, fact: str) -> tuple[bool, str]:
        ok, how = contains_fact(answer, fact)
        if ok:
            return True, f"deterministic ({how})"
        if self.use_llm and how != "number-missing":
            return self.llm_fact(answer, fact)
        return False, f"deterministic ({how})"

    # -------------------------------------------------------------- calibration audit
    def run_audit(self, cases: list[dict[str, Any]], seed: int = 5, log=print) -> dict[str, Any]:
        if not self.use_llm:
            self.audit = {"enabled": False, "reason": "LLM judge disabled by configuration"}
            return self.audit
        rng = random.Random(seed)
        facts = [f for c in cases if not c["expected"]["refuse"] for f in c["expected"]["key_facts"] if len(f.split()) >= 2]
        rng.shuffle(facts)
        controls: list[tuple[str, str, bool, str]] = []
        for f in facts[:6]:
            other = next((g for g in facts if g != f and not (numbers(g) & numbers(f)) and not contains_fact(g, f)[0]), None)
            controls.append((f"Yes. Per the policy, {f}. Let me know if you need anything else.", f, True, "positive"))
            if other:
                controls.append((f"According to the documents, {other}.", f, False, "wrong fact"))
            nums = sorted(numbers(f))
            if nums:
                wrong = f.replace(fmt(nums[0]), fmt(nums[0] * 2 + 1), 1)
                if wrong != f:
                    padding = ("This is covered in detail in the relevant section, and it applies to all staff in every "
                               "office, subject to the usual approvals and conditions described elsewhere. ")
                    controls.append((padding + wrong + ". " + padding, f, False, "verbose + wrong number"))
        results = []
        for ans, fact, expect, kind in controls:
            got, why = self.llm_fact(ans, fact)
            results.append({"kind": kind, "expected": expect, "got": got, "why": why})
        correct = sum(r["expected"] == r["got"] for r in results)
        acc = correct / len(results) if results else 0.0
        by_kind = {}
        for r in results:
            k = by_kind.setdefault(r["kind"], [0, 0])
            k[0] += r["expected"] == r["got"]
            k[1] += 1
        order_dep = sum("order-dependent" in r["why"] for r in results)
        self.audit = {"enabled": acc >= 0.85, "controls": len(results), "accuracy": round(acc, 3), "order_dependent": order_dep,
                      "by_kind": {k: f"{v[0]}/{v[1]}" for k, v in by_kind.items()}, "details": results,
                      "reason": "passed calibration" if acc >= 0.85 else "failed calibration (<85%); deterministic checks only"}
        self.use_llm = self.audit["enabled"]
        log(f"judge audit: {correct}/{len(results)} controls correct -> LLM judge {'ON' if self.use_llm else 'OFF'}")
        return self.audit

    # -------------------------------------------------------------- per case
    def grade(self, case: dict[str, Any], res: dict[str, Any]) -> dict[str, Any]:
        exp = case["expected"]
        answer = res["answer"]
        refused = res["refused"]
        retrieved_docs = {s["doc"] for s in res["sources"]}
        retrieved_chunks = {s["chunk_id"] for s in res["sources"]}
        tool_docs = {d for c in res["tool_calls"] if c["tool"] == "csv_lookup" for d in exp["sources"] if d in c["result"]}
        cited_docs = {s["doc"] for s in res["sources"] if s["label"] in res["citations"]}
        used_tools = {c["tool"] for c in res["tool_calls"] if c["label"] in res["citations"]}
        bad_numbers = [v for v in res["contract"]["violations"] if v.startswith("numbers not found")]
        if res["contract"].get("blocked_by_number_check"):
            bad_numbers.append("answer blocked by the runtime number check")

        g: dict[str, Any] = {"case_id": case["id"], "type": case["type"], "split": case.get("split", "dev"), "refused": refused,
                             "expected_refuse": exp["refuse"], "contract_violations": res["contract"]["violations"],
                             "blocked_by_number_check": bool(res["contract"].get("blocked_by_number_check"))}
        if exp["refuse"]:
            g.update(passed=refused, correct=refused, grounded=None, fact_recall=None,
                     reason="refused as required" if refused else "answered a question it must refuse")
            if not refused:
                g["retrieved_expected"] = None
            return g

        # Retrieval check is chunking-independent: were the expected facts in front of the model at all?
        context = " ".join(s["text"] for s in res["sources"]) + " " + " ".join(c["result"] for c in res["tool_calls"])
        if case["type"] == "tool":
            g["retrieved_expected"] = bool(tool_docs) or bool(set(exp["sources"]) & retrieved_docs)
        else:
            g["retrieved_expected"] = all(contains_fact(context, f)[0] for f in exp["key_facts"])
        _ = retrieved_chunks
        if refused:
            g.update(passed=False, correct=False, grounded=False, fact_recall=0.0, fact_checks=[],
                     reason="refused a question the documents answer")
            return g
        checks = [{"fact": f, **dict(zip(("ok", "how"), self.fact(answer, f)))} for f in exp["key_facts"]]
        recall = sum(c["ok"] for c in checks) / len(checks) if checks else 1.0
        need = 1.0 if len(checks) < 3 else 0.66
        correct = recall >= need
        grounded = bool(res["citations"]) and not bad_numbers and (
            bool(cited_docs & set(exp["sources"])) or bool(used_tools) or bool(tool_docs))
        g.update(fact_checks=checks, fact_recall=round(recall, 2), correct=correct, grounded=grounded,
                 hallucinated_numbers=bad_numbers, passed=correct and grounded)
        if g["passed"]:
            g["reason"] = "correct and grounded"
        elif not correct:
            missing = [c["fact"] for c in checks if not c["ok"]]
            g["reason"] = f"missing expected fact(s): {missing}"
        else:
            g["reason"] = "facts present but " + ("unsupported numbers in answer" if bad_numbers else "not cited to the expected source")
        return g


def fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def scorecard(grades: list[dict[str, Any]], split: str | None = None) -> dict[str, Any]:
    gs = [g for g in grades if split is None or g["split"] == split]
    n = len(gs)
    if not n:
        return {"n": 0}
    ans = [g for g in gs if not g["expected_refuse"]]
    ref = [g for g in gs if g["expected_refuse"]]
    by_type: dict[str, list[int]] = {}
    for g in gs:
        t = by_type.setdefault(g["type"], [0, 0])
        t[0] += bool(g["passed"])
        t[1] += 1
    passed = sum(bool(g["passed"]) for g in gs)
    return {
        "n": n, "passed": passed, "pass_rate": round(passed / n, 4), "ci95": wilson(passed, n),
        "answerable_correct": round(sum(bool(g["correct"]) for g in ans) / len(ans), 3) if ans else None,
        "grounded_rate": round(sum(bool(g.get("grounded")) for g in ans) / len(ans), 3) if ans else None,
        "mean_fact_recall": round(sum(g.get("fact_recall") or 0 for g in ans) / len(ans), 3) if ans else None,
        "refusal_accuracy": round(sum(bool(g["passed"]) for g in ref) / len(ref), 3) if ref else None,
        "over_refusals": sum(1 for g in ans if g["refused"]),
        "by_type": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_type.items())},
    }


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)]
