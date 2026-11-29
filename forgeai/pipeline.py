"""The factory: brief + documents -> requirements -> agent -> evals -> judge -> optimise -> report.

Progress is tracked as 11 real stages. Each stage is marked running/done/failed by the code that does the
work, so the UI's progress bar can never run ahead of the backend."""
from __future__ import annotations

import copy
import datetime as dt
import json
import shutil
import time
import traceback
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from .agent import Agent
from .config import Settings
from .dispute import audit_failures
from .docs import Document, load_folder
from .evalgen import EvalBuilder
from .generator import PROMPT_STYLES, build_definition, choose_retrieval, generate_prompts, select_tools
from .guard import check_groundability
from .intake import requirements_markdown, run_intake
from .interaction import Interaction
from .judge import Judge, scorecard
from .llm import LLM, BudgetExceeded, Usage
from .optimizer import Optimizer, classify
from .report import build_report, iteration_markdown
from .retrieval import chunk_document

STAGES = [
    ("inspect_brief", "Inspecting brief"),
    ("inspect_documents", "Inspecting documents"),
    ("requirements", "Generating requirements"),
    ("groundability", "Groundability analysis"),
    ("indexing", "Indexing documents"),
    ("definition", "Generating agent definition"),
    ("evalgen", "Generating evaluations"),
    ("evaluate", "Running evaluations"),
    ("diagnose", "Diagnosing failures"),
    ("optimize", "Optimizing"),
    ("report", "Generating final report"),
]


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def scores(grades: list[dict[str, Any]]) -> dict[str, Any]:
    return {"all": scorecard(grades), "dev": scorecard(grades, "dev"), "holdout": scorecard(grades, "holdout")}


def run_eval(agent: Agent, cases: list[dict[str, Any]], judge: Judge, log: Callable[[str], None], label: str,
             progress: Callable[[int, int], None] | None = None):
    grades, results = [], {}
    t0 = time.time()
    for i, c in enumerate(cases, 1):
        res = agent.answer(c["question"])
        results[c["id"]] = res
        g = judge.grade(c, res)
        grades.append(g)
        if progress:
            progress(i, len(cases))
        if i % 5 == 0 or i == len(cases):
            ok = sum(bool(x["passed"]) for x in grades)
            log(f"{label}: {i}/{len(cases)} cases run, {ok} passing ({time.time()-t0:.0f}s)")
    return grades, results


def slim_results(results: dict[str, dict]) -> dict[str, dict]:
    """Per-case results as committed: retrieved chunk text is kept (truncated) so a failure can be inspected."""
    return {k: {"answer": v["answer"], "citations": v["citations"], "refused": v["refused"],
                "sources": [{"label": s["label"], "doc": s["doc"], "chunk_id": s["chunk_id"], "score": s["score"],
                             "heading": s.get("heading", ""), "text": s.get("text", "")[:700]} for s in v["sources"]],
                "tool_calls": v["tool_calls"], "contract": v["contract"]} for k, v in results.items()}


class Factory:
    def __init__(self, settings: Settings, interaction: Interaction, out_dir: str | Path,
                 log: Callable[[str], None] | None = None, tournament: bool = True, use_llm_judge: bool = True,
                 source: str = "cli"):
        self.s = settings
        self.interaction = interaction
        self.out = Path(out_dir)
        self.tournament = tournament
        self.use_llm_judge = use_llm_judge
        self.source = source
        self._ext_log = log
        self.usage = Usage(settings.max_tokens, settings.max_minutes)
        self.llm = LLM(settings, self.usage)
        self.judge_llm = self.llm.with_model(settings.judge) if settings.judge != settings.model else self.llm
        self.stage = "starting"
        self.events: list[dict[str, Any]] = []
        self.stages: dict[str, dict[str, Any]] = {k: {"key": k, "label": lbl, "status": "pending", "detail": ""} for k, lbl in STAGES}
        self.current: str | None = None
        self.live: dict[str, Any] = {}  # artifacts as they appear, for the UI

    # ------------------------------------------------------------------ logging / stages
    def log(self, msg: str) -> None:
        ev = {"t": dt.datetime.now().strftime("%H:%M:%S"), "stage": self.current or self.stage, "msg": msg}
        self.events.append(ev)
        with (self.out / "events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        if self._ext_log:
            self._ext_log(f"[{ev['t']}] {ev['stage']:<17} {msg}")

    def set_stage(self, stage: str) -> None:  # coarse label kept for logs
        self.stage = stage

    def begin(self, key: str, detail: str = "") -> None:
        st = self.stages[key]
        if st["status"] != "running":
            st.update(status="running", started=time.time(), detail=detail or st["detail"])
            self.current = key
            self.log(f"--- {st['label']}")
        elif detail:
            st["detail"] = detail

    def finish(self, key: str, detail: str = "", status: str = "done") -> None:
        st = self.stages[key]
        st.update(status=status, ended=time.time(), detail=detail or st["detail"])
        if "started" not in st:
            st["started"] = st["ended"]
        self._persist_stages()

    def detail(self, key: str, detail: str) -> None:
        self.stages[key]["detail"] = detail

    def _persist_stages(self) -> None:
        write_json(self.out / "stages.json", list(self.stages.values()))

    # ------------------------------------------------------------------ main
    def run(self, brief: str, docs_folder: str | Path) -> dict[str, Any]:
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "events.jsonl").write_text("", encoding="utf-8")
        (self.out / "error.json").unlink(missing_ok=True)
        (self.out / "brief.md").write_text(brief.strip() + "\n", encoding="utf-8")
        write_json(self.out / "build.json", {"created": dt.datetime.now().isoformat(timespec="seconds"), "source": self.source,
                                              "interaction": self.interaction.mode, "model": self.s.model, "status": "running"})
        try:
            return self._run(brief, docs_folder)
        except Exception as e:
            key = self.current or "inspect_brief"
            self.stages[key].update(status="failed", ended=time.time(), detail=f"{type(e).__name__}: {e}")
            for k, st in self.stages.items():
                if st["status"] == "running" and k != key:
                    st["status"] = "failed"
            self._persist_stages()
            self.log(f"FAILED in '{self.stages[key]['label']}': {type(e).__name__}: {e}")
            write_json(self.out / "error.json", {"stage": key, "stage_label": self.stages[key]["label"],
                                                 "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-3000:],
                                                 "time": dt.datetime.now().isoformat(timespec="seconds")})
            raise

    def _run(self, brief: str, docs_folder: str | Path) -> dict[str, Any]:
        # 1. brief
        self.begin("inspect_brief")
        words = len(brief.split())
        if words < 8:
            raise ValueError(f"the brief has only {words} words - describe who the assistant serves and what it must answer")
        if not self.llm.ping():
            raise RuntimeError(f"cannot reach the model server at {self.s.base_url} - is Ollama running?")
        self.live["brief"] = {"words": words, "text": brief}
        self.finish("inspect_brief", f"{words} words; model server reachable ({self.s.model})")

        # 2. documents
        self.begin("inspect_documents")
        kdir = self.out / "knowledge"
        if kdir.exists():
            shutil.rmtree(kdir)
        shutil.copytree(docs_folder, kdir)
        docs = load_folder(kdir)
        self.live["documents"] = [d.profile() for d in docs]
        self.log(f"{len(docs)} document(s): " + ", ".join(f"{d.name} ({d.kind}, {d.words} words)" for d in docs))
        self.finish("inspect_documents", f"{len(docs)} document(s), {sum(d.words for d in docs):,} words")

        # 3. requirements (intake interview)
        self.begin("requirements")
        req = run_intake(self.llm, brief, docs, self.interaction, self.log)
        self.live["clarifications"] = req.get("clarifications", [])
        self.live["requirements"] = req
        self.finish("requirements", f"{len(req.get('clarifications', []))} clarifying question(s); "
                                    f"{len(req['must_answer_topics'])} must-answer, {len(req['must_refuse_topics'])} must-refuse topics")

        # 4. groundability + human checkpoint
        self.begin("groundability")
        req = check_groundability(self.llm, req, docs, self.log)
        self.live["requirements"] = req
        summ = req["groundability"]["summary"]
        self.detail("groundability", "awaiting requester approval" if self.interaction.mode != "auto" else "")
        req, decision = self.interaction.approve(req)
        req["checkpoint"] = decision
        self.live["requirements"] = req
        self.log(f"requirements {decision}")
        write_json(self.out / "01_requirements.json", req)
        (self.out / "01_requirements.md").write_text(requirements_markdown(req), encoding="utf-8")
        self.finish("groundability", f"{summ.get('supported',0)} supported, {summ.get('partial',0)} partial, "
                                     f"{summ.get('unsupported',0)} unsupported; {decision}")

        # 5. indexing
        self.begin("indexing")
        retrieval = choose_retrieval(docs)
        ch = retrieval["chunking"]
        n_chunks = sum(len(chunk_document(d, ch["chunk_words"], ch["overlap_words"], ch["csv_rows_per_chunk"])) for d in docs)
        self.log(f"retrieval: {retrieval['rationale']}")
        self.live["indexing"] = {"chunks": n_chunks, **retrieval}
        self.finish("indexing", f"{n_chunks} chunks of ~{ch['chunk_words']} words, BM25 top_k={retrieval['retrieval']['top_k']}")

        # 6. agent definition
        self.begin("definition")
        tools, decisions = select_tools(self.llm, req, docs, self.log)
        write_json(self.out / "02_tool_selection.json", decisions)
        self.live["tools"] = decisions
        styles = list(PROMPT_STYLES) if self.tournament else ["strict"]
        candidates = generate_prompts(self.llm, req, styles, self.log)
        write_json(self.out / "02_prompt_candidates.json", candidates)
        base_defs = [build_definition(self.s, req, docs, c["system_prompt"], tools, retrieval, req["title"]) for c in candidates]
        write_json(self.out / "agent_v0.json", base_defs[0])
        self.finish("definition", f"{len(tools)}/4 tools attached; {len(candidates)} prompt candidate(s)")

        # 7. eval generation
        self.begin("evalgen")
        evalset = EvalBuilder(self.llm, req, docs, [t["name"] for t in tools], log=self.log).build()
        write_json(self.out / "03_evalset.json", evalset)
        cases = evalset["cases"]
        cases_by_id = {c["id"]: c for c in cases}
        self.live["evalset"] = {"counts": evalset["counts"], "n": len(cases), "rejected": len(evalset["rejected"])}
        self.finish("evalgen", f"{len(cases)} cases kept, {len(evalset['rejected'])} rejected by verification")

        # 8. evaluation (judge audit + baseline / tournament)
        self.begin("evaluate", "auditing the judge")
        judge = Judge(self.judge_llm, self.use_llm_judge)
        audit = judge.run_audit(cases, log=self.log)
        write_json(self.out / "04_judge_audit.json", audit)
        ctx: dict[str, Any] = {"requirements": req, "tool_decisions": decisions, "evalset": evalset, "judge_audit": audit,
                               "model": self.s.model, "judge_model": self.s.judge, "iterations": []}
        stop_reason = "max iterations reached (3)"
        iterations: list[dict[str, Any]] = ctx["iterations"]
        self.live["iterations"] = iterations
        try:
            tour, best = [], None
            for ci, (c, d) in enumerate(zip(candidates, base_defs), 1):
                label = f"prompt '{c['style']}' ({ci}/{len(candidates)})"
                agent = Agent(d, docs, self.llm)
                grades, results = run_eval(agent, cases, judge, self.log, f"prompt '{c['style']}'",
                                           progress=lambda i, n, label=label: self.detail("evaluate", f"{label}: case {i}/{n}"))
                sc = scores(grades)
                tour.append({"style": c["style"], "words": len(c["system_prompt"].split()), **sc, "winner": False})
                key = (sc["dev"]["pass_rate"], sc["dev"].get("grounded_rate") or 0, -len(c["system_prompt"]))
                if best is None or key > best[0]:
                    best = (key, c["style"], d, grades, results)
            assert best is not None
            _, style, cur_def, cur_grades, cur_results = best
            for t in tour:
                t["winner"] = t["style"] == style
            ctx["tournament"] = tour if len(tour) > 1 else None
            ctx["prompt_style"] = style
            write_json(self.out / "05_tournament.json", tour)
            base_sc = scores(cur_grades)
            self.log(f"baseline: prompt '{style}' selected - dev {base_sc['dev']['pass_rate']:.0%}")
            iterations.append(self._iter_record(0, cur_def, cur_grades, cur_results, [], "baseline", None, None, []))
            self.finish("evaluate", f"baseline {base_sc['all']['passed']}/{base_sc['all']['n']} pass; prompt '{style}' won"
                                    + (f" of {len(tour)}" if len(tour) > 1 else ""))

            # 9-10. critic / optimiser loop
            opt = Optimizer(self.llm, Agent(cur_def, docs, self.llm), cases, self.log)
            low_gain, ran_any = 0, False
            for it in range(1, self.s.max_iterations + 1):
                self.set_stage(f"iter {it}")
                before = scores(cur_grades)
                if before["dev"]["pass_rate"] >= 1.0:
                    stop_reason = "all dev cases pass"
                    break
                self.begin("diagnose", f"iteration {it}")
                groups = opt.plan(cur_grades, cur_results, cases_by_id)
                cat_counts = {k: len(v) for k, v in groups.items()}
                self.log(f"iteration {it} dev failures: " + ", ".join(f"{k} x{v}" for k, v in cat_counts.items()))
                self.finish("diagnose", f"iteration {it}: " + ", ".join(f"{k} ×{v}" for k, v in cat_counts.items()))
                self.begin("optimize", f"iteration {it}: choosing targeted fixes")
                ran_any = True
                opt.agent = Agent(cur_def, docs, self.llm)
                new_def, changes = opt.apply(cur_def, groups)
                applied = [c for c in changes if not c.get("rejected")]
                for c in changes:
                    self.log(("rejected: " if c.get("rejected") else "fix: ") + c["change"])
                if not applied:
                    stop_reason = "no untried targeted fix left for the remaining failures"
                    iterations.append(self._iter_record(it, cur_def, cur_grades, cur_results, changes, "no change", None, None, [], cat_counts))
                    break
                agent = Agent(new_def, docs, self.llm)
                grades, results = run_eval(agent, cases, judge, self.log, f"iter {it}",
                                           progress=lambda i, n, it=it: self.detail("optimize", f"iteration {it}: re-running case {i}/{n}"))
                after = scores(grades)
                gmap = {g["case_id"]: g for g in grades}
                prev = {g["case_id"]: g for g in cur_grades}
                for c in applied:
                    c["fixed"] = [cid for cid in c["addresses"] if gmap[cid]["passed"]]
                broke = [cid for cid, g in gmap.items() if prev[cid]["passed"] and not g["passed"]]
                b, a = before["dev"]["pass_rate"], after["dev"]["pass_rate"]
                keep = a > b or (a == b and (after["all"]["pass_rate"] > before["all"]["pass_rate"]))
                decision = "kept" if keep else "reverted"
                self.log(f"dev {b:.0%} -> {a:.0%}: {decision}")
                iterations.append(self._iter_record(it, new_def, grades, results, changes, decision, b, a, broke, cat_counts))
                if keep:
                    cur_def, cur_grades, cur_results = new_def, grades, results
                else:
                    opt.mark_reverted(applied)
                low_gain = low_gain + 1 if (a - b) < self.s.min_gain else 0
                if low_gain >= 2:
                    stop_reason = f"early stop: two iterations in a row gained < {self.s.min_gain:.0%} on dev (budget rule)"
                    break
            n_it = len(iterations) - 1
            if ran_any:
                self.finish("diagnose", f"{n_it} iteration(s) diagnosed")
                self.finish("optimize", f"{sum(1 for i in iterations[1:] if i['decision']=='kept')} kept, "
                                        f"{sum(1 for i in iterations[1:] if i['decision']=='reverted')} reverted; {stop_reason}")
            else:
                self.finish("diagnose", "nothing to diagnose: " + stop_reason, status="skipped")
                self.finish("optimize", "no optimisation needed: " + stop_reason, status="skipped")
        except BudgetExceeded as e:
            stop_reason = f"budget: {e}"
            self.log(stop_reason)
            if not iterations:
                raise
            for k in ("evaluate", "diagnose", "optimize"):
                if self.stages[k]["status"] in ("running", "pending"):
                    self.finish(k, stop_reason, status="skipped")

        # 11. outputs
        self.begin("report")
        final_def = copy.deepcopy(cur_def)
        final_def["factory"] = {"prompt_style": ctx["prompt_style"], "iterations": len(iterations) - 1, "stop_reason": stop_reason,
                                "final_scores": scores(cur_grades)}
        write_json(self.out / "agent.json", final_def)
        write_json(self.out / "06_iteration_log.json", iterations)
        (self.out / "06_iteration_log.md").write_text(iteration_markdown(iterations), encoding="utf-8")
        final_scores = scores(cur_grades)
        self.detail("report", "auditing failing tests")
        try:
            disputes = audit_failures(self.judge_llm, cases, cur_grades, cur_results, docs, self.log)
        except BudgetExceeded:
            disputes = []
        n_disp = sum(d["disputed"] for d in disputes)
        a = final_scores["all"]
        final_scores["all"]["disputed_tests"] = n_disp
        final_scores["all"]["pass_rate_if_disputed_tests_are_wrong"] = round((a["passed"] + n_disp) / a["n"], 4) if a["n"] else None
        write_json(self.out / "08_disputed_tests.json", disputes)
        ctx["disputes"] = disputes
        write_json(self.out / "scorecard.json", {"final": final_scores, "per_iteration": [
            {"iteration": i["iteration"], "decision": i["decision"], **i["scores"]} for i in iterations]})
        write_json(self.out / "07_final_results.json", {"grades": cur_grades, "results": slim_results(cur_results)})
        ctx.update(definition=final_def, final_grades=cur_grades, final_results=cur_results, final_scores=final_scores,
                   stop_reason=stop_reason, usage=self.usage.snapshot())
        (self.out / "REPORT.md").write_text(build_report(ctx), encoding="utf-8")
        write_json(self.out / "run.json", {"finished": dt.datetime.now().isoformat(timespec="seconds"), "model": self.s.model,
                                           "judge_model": self.s.judge, "interaction": self.interaction.mode, "source": self.source,
                                           "documents": len(docs), "iterations": len(iterations) - 1,
                                           "stop_reason": stop_reason, "usage": self.usage.snapshot(), "final": final_scores["all"]})
        b = json.loads((self.out / "build.json").read_text(encoding="utf-8"))
        b["status"] = "finished"
        write_json(self.out / "build.json", b)
        self.finish("report", f"{final_scores['all']['passed']}/{final_scores['all']['n']} pass; {n_disp} disputed test(s)")
        self.log(f"done: {final_scores['all']['passed']}/{final_scores['all']['n']} pass - see REPORT.md")
        self.current = None
        self.set_stage("done")
        return {"out_dir": str(self.out), "scores": final_scores, "stop_reason": stop_reason}

    def _iter_record(self, n, d, grades, results, changes, decision, before, after, broke, cats=None) -> dict[str, Any]:
        rec = {"iteration": n, "status": "baseline" if n == 0 else decision, "decision": decision, "scores": scores(grades),
               "changes": changes, "score_before": before, "score_after": after, "broke": broke,
               "failed_cases": [g["case_id"] for g in grades if not g["passed"]],
               "failure_categories": cats or dict(Counter(classify(g)[0] for g in grades if not g["passed"] and g["split"] == "dev")),
               "definition_patch_count": len(d.get("prompt_patches", [])),
               "retrieval": d["knowledge"]["retrieval"], "chunking": d["knowledge"]["chunking"]}
        it_dir = self.out / "iterations"
        write_json(it_dir / f"iter_{n}.json", {"record": rec, "definition": d, "grades": grades, "results": slim_results(results)})
        return rec


def load_brief(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8").strip()


def docs_of(definition_path: Path) -> list[Document]:
    d = json.loads(definition_path.read_text(encoding="utf-8"))
    return load_folder(definition_path.parent / d["knowledge"]["folder"])
