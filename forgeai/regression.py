"""Regression mode (stretch): documents changed -> regenerate the agent -> re-run the OLD eval set ->
separate real regressions from tests that are stale because the documents themselves changed."""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any, Callable

from .agent import Agent
from .config import Settings
from .docs import load_folder
from .generator import choose_retrieval
from .judge import Judge, scorecard
from .llm import LLM
from .pipeline import run_eval, slim_results, write_json
from .retrieval import BM25Index, chunk_document
from .textmatch import norm


def regress(settings: Settings, run_dir: Path, new_docs: Path, out: Path, log: Callable[[str], None] = print) -> Path:
    old_def = json.loads((run_dir / "agent.json").read_text(encoding="utf-8"))
    evalset = json.loads((run_dir / "03_evalset.json").read_text(encoding="utf-8"))
    old = json.loads((run_dir / "07_final_results.json").read_text(encoding="utf-8"))
    old_grades = {g["case_id"]: g for g in old["grades"]}
    cases = evalset["cases"]

    out.mkdir(parents=True, exist_ok=True)
    kdir = out / "knowledge"
    if kdir.exists():
        shutil.rmtree(kdir)
    shutil.copytree(new_docs, kdir)
    docs = load_folder(kdir)

    old_hash = {d["file"]: d["sha256"] for d in old_def["knowledge"]["documents"]}
    new_hash = {d.name: d.sha256 for d in docs}
    doc_changes = {
        "changed": sorted(n for n in new_hash if n in old_hash and new_hash[n] != old_hash[n]),
        "added": sorted(n for n in new_hash if n not in old_hash),
        "removed": sorted(n for n in old_hash if n not in new_hash),
    }
    log(f"regression: documents changed={doc_changes['changed']} added={doc_changes['added']} removed={doc_changes['removed']}")

    # Regenerate: keep the factory's tuned prompt, patches, tools and contract; recompute document-dependent parts.
    new_def = copy.deepcopy(old_def)
    fresh = choose_retrieval(docs)
    new_def["knowledge"]["documents"] = [{"id": d.id, "file": d.name, "kind": d.kind, "sha256": d.sha256} for d in docs]
    new_def["knowledge"]["chunking"] = {**fresh["chunking"], "chunk_words": min(fresh["chunking"]["chunk_words"], old_def["knowledge"]["chunking"]["chunk_words"])}
    new_def["knowledge"]["retrieval"]["top_k"] = max(fresh["retrieval"]["top_k"], old_def["knowledge"]["retrieval"]["top_k"])
    new_def["regenerated_from"] = str(run_dir)
    write_json(out / "agent.json", new_def)

    usage_llm = LLM(settings)
    judge = Judge(usage_llm)
    judge.run_audit(cases, log=log)
    agent = Agent(new_def, docs, usage_llm)
    grades, results = run_eval(agent, cases, judge, log, "regression")

    all_text = "\n".join(d.text for d in docs)
    all_norm = norm(all_text)
    idx = BM25Index([c for d in docs for c in chunk_document(d, 120, 20)])
    rows: list[dict[str, Any]] = []
    for g in grades:
        c = next(x for x in cases if x["id"] == g["case_id"])
        before, after = bool(old_grades.get(g["case_id"], {}).get("passed")), bool(g["passed"])
        # exact (normalised) text, not fuzzy matching: "21 working days" must not be "found" via "within 21 days"
        stale = [f for f in c["expected"]["key_facts"] if c["type"] != "tool" and norm(f) not in all_norm]
        if before and after:
            status = "stable"
        elif not before and after:
            status = "improved"
        elif before and not after:
            status = "stale test (document changed)" if stale else "REGRESSION"
        else:
            status = "still failing" + (" (stale test)" if stale else "")
        row = {"case_id": g["case_id"], "type": c["type"], "question": c["question"], "before": before, "after": after,
               "status": status, "stale_facts": stale, "answer": results[g["case_id"]]["answer"]}
        if stale:
            hit = idx.search(c["question"], 1)
            row["new_document_text"] = hit[0][0].text[:300] if hit else ""
        rows.append(row)

    # Which document edits does the old eval set even exercise? Sentence-level diff, old vs new.
    import re as _re

    def sentences(text: str) -> set[str]:
        return {s.strip() for s in _re.split(r"(?<=[.;])\s+|\n+", text) if len(s.split()) >= 4}

    old_docs = load_folder(run_dir / "knowledge")
    old_s = set().union(*(sentences(d.text) for d in old_docs))
    new_s = set().union(*(sentences(d.text) for d in docs))
    removed_s = sorted(old_s - new_s)
    all_facts = [(c["id"], f) for c in cases for f in c["expected"]["key_facts"]]
    edits = []
    for s in removed_s:
        covered = [cid for cid, f in all_facts if norm(f) in norm(s)]
        edits.append({"old_text": s[:220], "covered_by": sorted(set(covered))})
    added_s = sorted(new_s - old_s)

    sc_old, sc_new = scorecard(old["grades"]), scorecard(grades)
    write_json(out / "regression.json", {"doc_changes": doc_changes, "before": sc_old, "after": sc_new, "cases": rows,
                                         "grades": grades, "results": slim_results(results)})
    n_reg = sum(r["status"] == "REGRESSION" for r in rows)
    n_stale = sum("stale" in r["status"] for r in rows)
    md = [f"# Regression report - {old_def['title']}", "",
          f"Old run: `{run_dir.as_posix()}` · new documents: `{new_docs.as_posix()}`", "",
          f"Documents changed: {', '.join(doc_changes['changed']) or 'none'}; added: {', '.join(doc_changes['added']) or 'none'}; "
          f"removed: {', '.join(doc_changes['removed']) or 'none'}.", "",
          f"**Old eval set on the regenerated agent: {sc_new['passed']}/{sc_new['n']} ({sc_new['pass_rate']:.0%}), was "
          f"{sc_old['passed']}/{sc_old['n']} ({sc_old['pass_rate']:.0%}).**", "",
          f"- Real regressions (facts still in the documents, agent now wrong): **{n_reg}**",
          f"- Stale tests (expected fact no longer in the documents - the eval set needs regenerating, not the agent fixing): **{n_stale}**",
          f"- Improved: {sum(r['status']=='improved' for r in rows)} · stable: {sum(r['status']=='stable' for r in rows)}", "",
          "| Case | Type | Before | After | Status | Question | Detail |", "|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["status"] == "stable", r["case_id"])):
        detail = ""
        if r["stale_facts"]:
            detail = f"expected {r['stale_facts']} no longer in docs; new text: \"{r.get('new_document_text','')[:120]}\""
        elif r["status"] == "REGRESSION":
            detail = f"answer: \"{r['answer'][:120]}\""
        q = r["question"].replace("|", "/")
        md.append(f"| {r['case_id']} | {r['type']} | {'pass' if r['before'] else 'fail'} | {'pass' if r['after'] else 'fail'} | "
                  f"{r['status']} | {q[:90]} | {detail.replace('|','/')} |")
    uncovered = [e for e in edits if not e["covered_by"]]
    md += ["", f"## Document edits vs test coverage ({len(edits)} changed sentence(s), {len(uncovered)} not tested by any case)", "",
           "| Old sentence (changed or removed) | Tested by |", "|---|---|"]
    md += [f"| {e['old_text'].replace('|','/')} | {', '.join(e['covered_by']) or '**no case - regenerate evals to cover it**'} |" for e in edits]
    if added_s:
        md += ["", "New wording in the updated documents:", ""] + [f"- {s[:220]}" for s in added_s[:20]]
    (out / "REGRESSION.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    write_json(out / "doc_diff.json", {"changed_sentences": edits, "new_sentences": added_s})
    log(f"regression: {n_reg} real regression(s), {n_stale} stale test(s)")
    return out / "REGRESSION.md"

