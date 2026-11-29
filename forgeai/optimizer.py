"""Stage 6: critic + optimizer. Classify every failure, apply a TARGETED fix (never a full regeneration),
re-run, keep the change only if the dev score does not drop. Every change is logged."""
from __future__ import annotations

import copy
import re
from typing import Any, Callable

from .config import load_prompt
from .intake import fill
from .llm import LLM
from .retrieval import BM25Index
from .textmatch import norm, numbers, overlap_ratio

CATEGORIES = ("retrieval_miss", "hallucination", "wrong_refusal", "prompt_defect")


def classify(g: dict[str, Any]) -> tuple[str, str] | None:
    """Deterministic root-cause rules, applied in order. Returns (category, rule that fired)."""
    if g["passed"]:
        return None
    if g["expected_refuse"]:
        return "wrong_refusal", "under-refusal: answered a question that must be refused"
    if not g.get("retrieved_expected"):
        return "retrieval_miss", "the expected facts were not in the retrieved context"
    if g.get("blocked_by_number_check"):
        return "hallucination", "draft answer stated unverifiable figures and was blocked by the number check"
    if g["refused"]:
        return "wrong_refusal", "over-refusal: refused although retrieval found the answer"
    if g.get("hallucinated_numbers"):
        return "hallucination", "answer states figures that are not in the cited sources"
    if not g.get("correct"):
        return "prompt_defect", "context had the facts but the answer omitted or garbled them"
    return "prompt_defect", "correct content but contract broken (citations / format)"


# ------------------------------------------------------------------ individual fixes
Fix = Callable[["Optimizer", dict[str, Any], list[dict[str, Any]]], dict[str, Any] | None]


def fix_top_k(opt, d, fails):
    r = d["knowledge"]["retrieval"]
    if r["top_k"] >= 9:
        return None
    old = r["top_k"]
    r["top_k"] = min(9, old + 2)
    return {"change": f"retrieval.top_k {old} -> {r['top_k']}", "why": "relevant chunks ranked just below the cut-off"}


def fix_query_rewrite(opt, d, fails):
    r = d["knowledge"]["retrieval"]
    if r.get("query_rewrite"):
        return None
    r["query_rewrite"] = True
    return {"change": "retrieval.query_rewrite off -> on", "why": "users' wording differs from document vocabulary; add LLM query rewriting (multi-query BM25)"}


def fix_smaller_chunks(opt, d, fails):
    c = d["knowledge"]["chunking"]
    if c["chunk_words"] <= 90:
        return None
    old = c["chunk_words"]
    c["chunk_words"] = max(80, int(old * 0.65))
    c["overlap_words"] = max(15, c["chunk_words"] // 5)
    return {"change": f"chunking.chunk_words {old} -> {c['chunk_words']}", "why": "large chunks dilute BM25 scores of the specific passage"}


def fix_number_check(opt, d, fails):
    oc = d["output_contract"]
    if oc.get("enforce_number_check"):
        return None
    oc["enforce_number_check"] = True
    d["generation"]["temperature"] = 0.0
    return {"change": "output_contract.enforce_number_check off -> on; temperature -> 0.0",
            "why": "answers contained figures absent from the sources; block unverifiable numbers at runtime"}


def fix_min_score(opt, d, fails):
    """Calibrate a low-evidence threshold on DEV cases only: best BM25 score of refusal vs answerable questions."""
    r = d["knowledge"]["retrieval"]
    if r.get("min_score"):
        return None
    idx: BM25Index = opt.agent.index
    pos = sorted(idx.max_score(c["question"]) for c in opt.dev_cases if not c["expected"]["refuse"])
    neg = sorted(idx.max_score(c["question"]) for c in opt.dev_cases if c["expected"]["refuse"])
    if not pos or not neg:
        return None
    # threshold below which at most ~10% of answerable dev questions fall
    thr = pos[max(0, int(len(pos) * 0.1) - 1)]
    caught = sum(s < thr for s in neg)
    if caught == 0:
        return None
    r["min_score"] = round(thr, 2)
    return {"change": f"retrieval.min_score 0 -> {r['min_score']} (low-evidence warning)",
            "why": f"calibrated on dev: flags {caught}/{len(neg)} refusal questions while sparing ~90% of answerable ones"}


def fix_relax_min_score(opt, d, fails):
    r = d["knowledge"]["retrieval"]
    if not r.get("min_score"):
        return None
    old = r["min_score"]
    r["min_score"] = round(old / 2, 2)
    return {"change": f"retrieval.min_score {old} -> {r['min_score']}", "why": "low-evidence warning was pushing answerable questions into refusals"}


def fix_scope_rule(opt, d, fails):
    rule = ("Before answering, check that the sources directly answer the question. If the question is about a topic "
            "the sources do not cover, or about one of the topics you must decline, refuse even if the sources mention related words.")
    return opt.add_patch(d, rule, "deterministic scope rule for under-refusal", fails)


def fix_llm_patch(opt, d, fails):
    return opt.llm_patch(d, fails)


def fix_extractive(opt, d, fails):
    g = d["generation"]
    if g.get("extractive"):
        return None
    g["extractive"] = True
    return {"change": "generation.extractive off -> on",
            "why": "the right passage was retrieved but facts were dropped or paraphrased away; answers now quote the source sentence first"}


def fix_refusal_recheck(opt, d, fails):
    """Over-refusal with the answer in context: give the model a second look when retrieval was strong.
    The threshold is calibrated on DEV answerable questions only."""
    g = d["generation"]
    if g.get("refusal_recheck"):
        return None
    idx: BM25Index = opt.agent.index
    pos = sorted(idx.max_score(c["question"]) for c in opt.dev_cases if not c["expected"]["refuse"])
    neg = sorted(idx.max_score(c["question"]) for c in opt.dev_cases if c["expected"]["refuse"])
    if not pos:
        return None
    thr = pos[len(pos) // 3]
    if neg:  # never below what most refusal questions score, so the re-check rarely fires on them
        thr = max(thr, neg[int(len(neg) * 0.8) - 1] if len(neg) > 1 else neg[0])
    g["refusal_recheck"] = round(thr, 2)
    return {"change": f"generation.refusal_recheck on (retrieval score >= {g['refusal_recheck']})",
            "why": "the model refused although strong passages were retrieved; re-ask once when retrieval is that strong"}


PLAYBOOK: dict[str, list[Fix]] = {
    "retrieval_miss": [fix_top_k, fix_query_rewrite, fix_smaller_chunks],
    "hallucination": [fix_number_check, fix_llm_patch],
    "wrong_refusal:under": [fix_scope_rule, fix_min_score, fix_llm_patch],
    "wrong_refusal:over": [fix_relax_min_score, fix_refusal_recheck, fix_llm_patch],
    "prompt_defect": [fix_extractive, fix_llm_patch],
}


class Optimizer:
    def __init__(self, llm: LLM, agent, cases: list[dict[str, Any]], log=print):
        self.llm, self.agent, self.log = llm, agent, log
        self.dev_cases = [c for c in cases if c.get("split") == "dev"]
        self.all_facts = [f for c in cases for f in c["expected"]["key_facts"]]
        self.all_questions = [c["question"] for c in cases]
        self.tried: set[str] = set()
        self.reverted_rules: set[str] = set()
        self.round = 0

    def mark_reverted(self, changes: list[dict[str, Any]]) -> None:
        """A reverted patch must not come back next iteration (the model would happily regenerate it)."""
        for c in changes:
            if c.get("rule"):
                self.reverted_rules.add(norm(c["rule"]))

    # -------------------------------------------------------------- prompt patches
    def leak_check(self, rule: str) -> str | None:
        """Reject patches that smuggle eval answers into the prompt (that would be overfitting, not fixing)."""
        r = norm(rule)
        if numbers(rule) - {1.0, 2.0}:
            return "contains specific numbers"
        for f in self.all_facts:
            nf = norm(f)
            if len(nf.split()) >= 2 and nf in r:
                return f"contains an expected answer ('{f}')"
        for q in self.all_questions:
            qt = norm(q).split()
            for i in range(len(qt) - 5):
                if " ".join(qt[i : i + 6]) in r:
                    return "copies wording from an eval question"
        if len(rule.split()) > 70:
            return "too long for a single targeted rule"
        return None

    def add_patch(self, d, rule: str, source: str, fails) -> dict[str, Any] | None:
        rule = re.sub(r"^[\s.\-*\"']+|[\s\"']+$", "", rule)
        if rule and rule[0].islower():
            rule = rule[0].upper() + rule[1:]
        if norm(rule) in self.reverted_rules:
            return {"rejected": True, "change": "prompt patch rejected: identical to a patch reverted earlier", "rule": rule}
        for p in d["prompt_patches"]:
            if p["rule"] == rule or (overlap_ratio(rule, p["rule"]) >= 0.7 and overlap_ratio(p["rule"], rule) >= 0.7):
                return {"rejected": True, "change": f"prompt patch rejected: near-duplicate of {p['id']}", "rule": rule}
        why_bad = self.leak_check(rule)
        if why_bad:
            self.log(f"optimizer: patch rejected ({why_bad}): {rule[:90]}")
            return {"rejected": True, "change": f"prompt patch rejected by leak check: {why_bad}", "rule": rule}
        pid = f"P{len(d['prompt_patches']) + 1}"
        d["prompt_patches"].append({"id": pid, "rule": rule, "source": source, "active": True})
        return {"change": f"prompt patch {pid} added: \"{rule}\"", "why": source, "rule": rule}

    def llm_patch(self, d, fails) -> dict[str, Any] | None:
        cat = fails[0]["_category"]
        examples = "\n\n".join(
            f"QUESTION: {f['_case']['question']}\nASSISTANT REPLIED: {f['_answer'][:350]}\nDIAGNOSIS: {f['_rule']}; {f['reason'][:160]}"
            for f in fails[:4])
        current = d["system_prompt"] + "\n" + "\n".join(p["rule"] for p in d["prompt_patches"])
        for attempt in range(2):
            try:
                obj = self.llm.json(fill(load_prompt("optimizer_prompt_patch"), category=cat.replace("_", " ")),
                                    f"CURRENT PROMPT:\n{current[:2500]}\n\nFAILING CASES:\n{examples}",
                                    stage="optimize", temperature=0.2 + 0.3 * attempt, seed=100 + attempt + 10 * self.round + len(d["prompt_patches"]))
            except Exception as e:  # noqa: BLE001
                return {"rejected": True, "change": f"patch generation failed: {e}"[:160]}
            rule = re.sub(r"\s+", " ", str(obj.get("rule", ""))).strip()
            if not rule:
                continue
            res = self.add_patch(d, rule, f"LLM-written rule for {cat}: {obj.get('rationale','')}".strip(), fails)
            if res and not res.get("rejected"):
                return res
        return {"rejected": True, "change": "no acceptable patch after 2 attempts"}

    # -------------------------------------------------------------- planning
    def plan(self, grades: list[dict[str, Any]], results: dict[str, dict[str, Any]], cases_by_id: dict[str, dict]) -> dict[str, list[dict]]:
        groups: dict[str, list[dict]] = {}
        for g in grades:
            if g["split"] != "dev":
                continue  # holdout failures are never shown to the optimiser
            c = classify(g)
            if not c:
                continue
            cat, rule = c
            key = cat
            if cat == "wrong_refusal":
                key = "wrong_refusal:under" if g["expected_refuse"] else "wrong_refusal:over"
            g2 = dict(g, _category=cat, _rule=rule, _case=cases_by_id[g["case_id"]], _answer=results[g["case_id"]]["answer"])
            groups.setdefault(key, []).append(g2)
        return dict(sorted(groups.items(), key=lambda kv: -len(kv[1])))

    def apply(self, definition: dict[str, Any], groups: dict[str, list[dict]], max_fixes: int = 2) -> tuple[dict[str, Any], list[dict]]:
        d = copy.deepcopy(definition)
        changes = []
        self.round += 1
        for key, fails in groups.items():
            if len([c for c in changes if not c.get("rejected")]) >= max_fixes:
                break
            for fx in PLAYBOOK[key]:
                tag = f"{key}:{fx.__name__}"
                if tag in self.tried and fx is not fix_llm_patch:
                    continue
                self.tried.add(tag)
                res = fx(self, d, fails)
                if res is None:
                    continue
                res.update(category=key, fix=fx.__name__, addresses=[f["case_id"] for f in fails])
                changes.append(res)
                if not res.get("rejected"):
                    break
        return d, changes
