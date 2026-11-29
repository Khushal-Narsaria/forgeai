"""ForgeAI workbench API + static UI.

  python -m forgeai serve            -> http://127.0.0.1:7860

Every number the UI shows comes from these endpoints, and every endpoint reads real build artifacts or
real in-process jobs. Nothing here fabricates a score.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import io
import json
import re
import shutil
import threading
import time
import traceback
import uuid
import zipfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .agent import Agent
from .config import ROOT, Settings
from .docs import SUPPORTED, load_document, load_folder
from .interaction import AutoInteraction, WebInteraction
from .judge import Judge, scorecard
from .llm import LLM
from .optimizer import classify
from .pipeline import STAGES, Factory, run_eval, slim_results, write_json
from .retrieval import chunk_document
from .tools import REGISTRY

RUNS = ROOT / "runs"
DEMOS = ROOT / "demos"
UPLOADS = ROOT / ".uploads"
WEB = ROOT / "web"
MAX_UPLOAD = 15 * 1024 * 1024

app = FastAPI(title="ForgeAI")
settings = Settings()
_jobs: dict[str, dict[str, Any]] = {}
_agents: dict[str, tuple[float, Agent]] = {}
_llm = LLM(settings)
_chat_lock = threading.Lock()

TOOL_CATEGORY = {"csv_lookup": "Structured data", "calculator": "Computation", "weather": "Public HTTP API", "current_date": "System"}
TOOL_LABEL = {"csv_lookup": "CSV lookup", "calculator": "Calculator", "weather": "Weather (open-meteo)", "current_date": "Current date"}


def _safe(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", name or "") or ".." in name:
        raise HTTPException(400, "bad name")
    return name


def _read(p: Path) -> Any:
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8")) if p.suffix == ".json" else p.read_text(encoding="utf-8")


def _build_dir(bid: str) -> Path:
    p = RUNS / _safe(bid)
    if not p.is_dir():
        raise HTTPException(404, "build not found")
    return p


# ------------------------------------------------------------------ meta
@app.get("/api/health")
def health():
    return {"model": settings.model, "judge_model": settings.judge, "provider": settings.provider,
            "base_url": settings.base_url if settings.provider == "ollama" else "(remote)", "model_server": _llm.ping(),
            "active_jobs": sum(1 for j in _jobs.values() if j["status"] == "running")}


@app.get("/api/demos")
def demos():
    out = []
    for d in sorted(DEMOS.iterdir()):
        if (d / "brief.md").exists() and (d / "docs").is_dir():
            out.append({"name": d.name, "brief": (d / "brief.md").read_text(encoding="utf-8").strip(),
                        "files": sorted(p.name for p in (d / "docs").iterdir() if p.is_file())})
    return out


# ------------------------------------------------------------------ builds
def _active_job_for(bid: str) -> dict[str, Any] | None:
    return next((j for j in _jobs.values() if j.get("build") == bid and j["kind"] == "build" and j["status"] == "running"), None)


def build_summary(p: Path) -> dict[str, Any] | None:
    if not (p / "brief.md").exists() and not (p / "run.json").exists():
        return None
    run, build, agent = _read(p / "run.json") or {}, _read(p / "build.json") or {}, _read(p / "agent.json") or {}
    err = _read(p / "error.json")
    final = run.get("final") or {}
    n_docs = run.get("documents")
    if n_docs is None and (p / "knowledge").is_dir():
        n_docs = sum(1 for f in (p / "knowledge").rglob("*") if f.is_file())
    created = build.get("created") or run.get("finished") or dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")
    ev = p / "events.jsonl"
    external_running = build.get("status") == "running" and not err and not run and ev.exists() and time.time() - ev.stat().st_mtime < 600
    if _active_job_for(p.name):
        status, reason = "running", "build in progress"
    elif external_running:
        status, reason = "running", "build in progress in another process (CLI)"
    elif err:
        status, reason = "failed", f"failed in {err.get('stage_label')}: {err.get('error')}"
    elif not run:
        status, reason = "interrupted", "no result and no error recorded (server stopped during the build)"
    else:
        n, passed, disputed = final.get("n", 0), final.get("passed", 0), final.get("disputed_tests", 0)
        failing = n - passed
        if n < 20:
            status, reason = "needs review", f"only {n} eval cases (target 20)"
        elif failing == 0:
            status, reason = "passed", "all eval cases pass"
        elif failing == disputed:
            status, reason = "needs review", f"{disputed} failing case(s) flagged as possible test errors - confirm them"
        else:
            status, reason = "needs review", f"{failing - disputed} eval case(s) still fail"
    brief = (_read(p / "brief.md") or "").strip()
    return {"id": p.name, "agent": agent.get("title") or (brief[:60] + ("…" if len(brief) > 60 else "")), "brief": brief,
            "created": created, "documents": n_docs, "score": final.get("pass_rate"), "passed": final.get("passed"),
            "n": final.get("n"), "ci95": final.get("ci95"), "iterations": run.get("iterations", (agent.get("factory") or {}).get("iterations")),
            "status": status, "status_reason": reason, "source": build.get("source") or run.get("source") or "cli",
            "tools": [t["name"] for t in agent.get("tools", [])], "has_agent": (p / "agent.json").exists(),
            "edited": bool(agent.get("edits")), "disputed": final.get("disputed_tests", 0)}


def all_builds() -> list[dict[str, Any]]:
    if not RUNS.exists():
        return []
    out = [s for p in RUNS.iterdir() if p.is_dir() for s in [build_summary(p)] if s]
    return sorted(out, key=lambda b: b["created"] or "", reverse=True)


@app.get("/api/builds")
def builds():
    return all_builds()


ACTIVITY = {"inspect_documents": "Documents inspected", "requirements": "Requirements generated", "groundability": "Groundability checked",
            "indexing": "Documents indexed", "definition": "Agent definition generated", "evalgen": "Evaluation cases created",
            "evaluate": "Evaluation completed", "optimize": "Optimization applied", "report": "Final report generated"}


@app.get("/api/overview")
def overview():
    bs = all_builds()
    finished = [b for b in bs if b["score"] is not None]
    acts = []
    for b in bs[:12]:
        for st in _read(RUNS / b["id"] / "stages.json") or []:
            if st.get("status") in ("done", "failed") and st["key"] in ACTIVITY and st.get("ended"):
                acts.append({"build": b["id"], "time": st["ended"], "status": st["status"],
                             "label": ACTIVITY[st["key"]] if st["status"] == "done" else f"{st['label']} failed", "detail": st.get("detail", "")})
    acts.sort(key=lambda a: a["time"], reverse=True)
    return {
        "total": len(bs), "passed": sum(b["status"] == "passed" for b in bs), "needs_review": sum(b["status"] == "needs review" for b in bs),
        "failed": sum(b["status"] in ("failed", "interrupted") for b in bs), "running": sum(b["status"] == "running" for b in bs),
        "avg_score": round(sum(b["score"] for b in finished) / len(finished), 4) if finished else None,
        "avg_iterations": round(sum(b["iterations"] or 0 for b in finished) / len(finished), 2) if finished else None,
        "eval_cases": sum(b["n"] or 0 for b in finished),
        "recent": bs[:8], "activity": acts[:16], "has_stage_logs": any((RUNS / b["id"] / "stages.json").exists() for b in bs),
    }


def _doc_inventory(folder: Path, chunking: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    ch = chunking or {"chunk_words": 160, "overlap_words": 30, "csv_rows_per_chunk": 1}
    out = []
    for f in sorted(folder.iterdir()) if folder.is_dir() else []:
        if not f.is_file():
            continue
        item: dict[str, Any] = {"name": f.name, "size": f.stat().st_size, "ext": f.suffix.lower().lstrip(".")}
        if f.suffix.lower() not in SUPPORTED:
            item.update(status="error", error=f"unsupported type {f.suffix}")
        else:
            try:
                d = load_document(f)
                if not d.text.strip():
                    raise ValueError("no extractable text (scanned PDF?)")
                chunks = chunk_document(d, ch["chunk_words"], ch["overlap_words"], ch.get("csv_rows_per_chunk", 1))
                item.update(status="parsed", kind=d.kind, words=d.words, pages=d.pages, rows=len(d.rows) or None,
                            columns=d.columns or None, chunks=len(chunks), sha256=d.sha256[:12], preview=d.text[:600])
            except Exception as e:  # noqa: BLE001
                item.update(status="error", error=f"{type(e).__name__}: {e}")
        out.append(item)
    return out


@app.get("/api/builds/{bid}")
def build_detail(bid: str):
    p = _build_dir(bid)
    agent = _read(p / "agent.json")
    extras = {}
    for q in RUNS.glob(bid + "_*"):
        for fname in ("REGRESSION.md", "COMPARISON.md"):
            if (q / fname).exists():
                extras[fname] = {"build": q.name, "markdown": _read(q / fname)}
    files = sorted(str(f.relative_to(p)).replace("\\", "/") for f in p.rglob("*") if f.is_file())
    return {
        "summary": build_summary(p), "run": _read(p / "run.json"), "build": _read(p / "build.json"), "brief": _read(p / "brief.md"),
        "error": _read(p / "error.json"), "stages": _read(p / "stages.json"), "report": _read(p / "REPORT.md"),
        "requirements": _read(p / "01_requirements.json"), "requirements_md": _read(p / "01_requirements.md"),
        "tool_selection": _read(p / "02_tool_selection.json"), "prompt_candidates": _read(p / "02_prompt_candidates.json"),
        "agent": agent, "evalset": _read(p / "03_evalset.json"), "judge_audit": _read(p / "04_judge_audit.json"),
        "tournament": _read(p / "05_tournament.json"), "iterations": _read(p / "06_iteration_log.json"),
        "scorecard": _read(p / "scorecard.json"), "disputes": _read(p / "08_disputed_tests.json"),
        "reevaluation": _read(p / "09_reevaluation.json"),
        "documents": _doc_inventory(p / "knowledge", (agent or {}).get("knowledge", {}).get("chunking")),
        "extras": extras, "files": files,
    }


@app.get("/api/builds/{bid}/evals")
def build_evals(bid: str):
    p = _build_dir(bid)
    ev, fin = _read(p / "03_evalset.json"), _read(p / "07_final_results.json")
    if not ev or not fin:
        raise HTTPException(404, "this build has no evaluation results")
    grades = {g["case_id"]: g for g in fin["grades"]}
    disputes = {d["case_id"]: d for d in (_read(p / "08_disputed_tests.json") or [])}
    rows = []
    for c in ev["cases"]:
        g, r = grades.get(c["id"], {}), fin["results"].get(c["id"], {})
        cl = classify(g) if g else None
        exp = c["expected"]
        score = (1.0 if g.get("passed") else 0.0) if exp["refuse"] else g.get("fact_recall")
        rows.append({"id": c["id"], "category": c["type"], "split": c.get("split"), "question": c["question"],
                     "expected": exp, "provenance": c.get("provenance"), "grade": g, "result": r, "score": score,
                     "status": "pass" if g.get("passed") else "fail", "failure": cl[0] if cl else None, "failure_rule": cl[1] if cl else None,
                     "dispute": disputes.get(c["id"])})
    return {"rows": rows, "scores": scorecard(fin["grades"]), "rejected": ev.get("rejected", []), "counts": ev.get("counts"),
            "judge_audit": _read(p / "04_judge_audit.json")}


@app.get("/api/builds/{bid}/documents/{name}")
def document_preview(bid: str, name: str):
    p = _build_dir(bid) / "knowledge" / _safe(name)
    if not p.is_file():
        raise HTTPException(404, "document not found")
    d = load_document(p)
    agent = _read(_build_dir(bid) / "agent.json") or {}
    ch = agent.get("knowledge", {}).get("chunking") or {"chunk_words": 160, "overlap_words": 30, "csv_rows_per_chunk": 1}
    chunks = chunk_document(d, ch["chunk_words"], ch["overlap_words"], ch.get("csv_rows_per_chunk", 1))
    return {"name": d.name, "kind": d.kind, "words": d.words, "pages": d.pages, "columns": d.columns, "rows": d.rows[:50],
            "text": d.text[:12000], "chunks": [{"id": c.id, "heading": c.heading, "text": c.text} for c in chunks[:80]]}


@app.get("/api/builds/{bid}/file/{path:path}")
def build_file(bid: str, path: str):
    base = _build_dir(bid).resolve()
    f = (base / path).resolve()
    if base not in f.parents or not f.is_file():
        raise HTTPException(404, "file not found")
    return FileResponse(f)


@app.get("/api/builds/{bid}/export")
def build_export(bid: str):
    base = _build_dir(bid)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in base.rglob("*"):
            if f.is_file():
                z.write(f, f"{bid}/{f.relative_to(base).as_posix()}")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="forgeai-build-{bid}.zip"'})


@app.put("/api/builds/{bid}/system_prompt")
def save_system_prompt(bid: str, body: dict[str, Any]):
    p = _build_dir(bid)
    agent = _read(p / "agent.json")
    if not agent:
        raise HTTPException(404, "this build has no agent definition")
    new = str(body.get("system_prompt", "")).strip()
    if len(new.split()) < 10:
        raise HTTPException(400, "system prompt is too short (minimum 10 words)")
    if new == agent["system_prompt"].strip():
        return {"saved": False, "message": "no change"}
    if not (p / "agent.factory.json").exists():
        write_json(p / "agent.factory.json", agent)  # keep the factory's evaluated version
    agent.setdefault("edits", []).append({"time": dt.datetime.now().isoformat(timespec="seconds"), "field": "system_prompt",
                                          "previous_sha": hashlib.sha256(agent["system_prompt"].encode()).hexdigest()[:12],
                                          "note": "edited by user after evaluation; re-run evaluation to measure it"})
    agent["system_prompt"] = new
    write_json(p / "agent.json", agent)
    _agents.pop(bid, None)
    return {"saved": True, "edits": len(agent["edits"])}


@app.post("/api/builds/{bid}/restore_factory_definition")
def restore_definition(bid: str):
    p = _build_dir(bid)
    orig = p / "agent.factory.json"
    if not orig.exists():
        raise HTTPException(400, "the definition has not been edited")
    shutil.copy(orig, p / "agent.json")
    orig.unlink()
    _agents.pop(bid, None)
    return {"restored": True}


@app.post("/api/builds/{bid}/reevaluate")
def reevaluate(bid: str):
    p = _build_dir(bid)
    if not (p / "agent.json").exists() or not (p / "03_evalset.json").exists():
        raise HTTPException(400, "this build has no agent definition or eval set")
    if any(j["kind"] == "reeval" and j["build"] == bid and j["status"] == "running" for j in _jobs.values()):
        raise HTTPException(409, "a re-evaluation of this build is already running")
    job_id = uuid.uuid4().hex[:10]
    job: dict[str, Any] = {"id": job_id, "kind": "reeval", "build": bid, "status": "running", "progress": [0, 0], "events": [],
                           "error": None, "result": None}
    _jobs[job_id] = job

    def work():
        try:
            agent_def = _read(p / "agent.json")
            cases = _read(p / "03_evalset.json")["cases"]
            llm = LLM(Settings())
            judge = Judge(llm)
            job["events"].append({"t": time.strftime("%H:%M:%S"), "msg": "auditing judge"})
            judge.run_audit(cases, log=lambda m: job["events"].append({"t": time.strftime("%H:%M:%S"), "msg": m}))
            agent = Agent(agent_def, load_folder(p / "knowledge"), llm)

            def prog(i, n):
                job["progress"] = [i, n]

            grades, results = run_eval(agent, cases, judge, lambda m: job["events"].append({"t": time.strftime("%H:%M:%S"), "msg": m}),
                                       "re-evaluation", progress=prog)
            fin = _read(p / "07_final_results.json") or {"grades": []}
            before = {g["case_id"]: g["passed"] for g in fin["grades"]}
            out = {"time": dt.datetime.now().isoformat(timespec="seconds"), "definition_edited": bool(agent_def.get("edits")),
                   "scores": scorecard(grades), "factory_scores": scorecard(fin["grades"]) if fin["grades"] else None,
                   "changed": [{"case_id": g["case_id"], "before": before.get(g["case_id"]), "after": g["passed"]}
                               for g in grades if before.get(g["case_id"]) != g["passed"]],
                   "grades": grades, "results": slim_results(results)}
            write_json(p / "09_reevaluation.json", out)
            job["result"] = {k: out[k] for k in ("scores", "factory_scores", "changed", "definition_edited")}
            job["status"] = "done"
        except Exception as e:  # noqa: BLE001
            job["status"], job["error"] = "failed", f"{type(e).__name__}: {e}"

    threading.Thread(target=work, daemon=True).start()
    return {"job": job_id}


# ------------------------------------------------------------------ upload sessions (documents are parsed on upload)
def _session_dir(sid: str) -> Path:
    d = UPLOADS / _safe(sid)
    if not d.is_dir():
        raise HTTPException(404, "upload session not found")
    return d


def _session_payload(sid: str) -> dict[str, Any]:
    d = _session_dir(sid)
    meta = _read(d.parent / f"{sid}.meta.json") or {}
    return {"upload_id": sid, "source": meta.get("source", "upload"), "brief": meta.get("brief"), "documents": _doc_inventory(d)}


@app.post("/api/uploads")
async def create_upload(files: list[UploadFile] = File(default=[])):
    sid = uuid.uuid4().hex[:12]
    d = UPLOADS / sid
    d.mkdir(parents=True)
    write_json(UPLOADS / f"{sid}.meta.json", {"source": "upload"})
    await _store(d, files)
    return _session_payload(sid)


@app.post("/api/uploads/{sid}/files")
async def add_files(sid: str, files: list[UploadFile] = File(default=[])):
    await _store(_session_dir(sid), files)
    return _session_payload(sid)


async def _store(d: Path, files: list[UploadFile]) -> None:
    for f in files:
        fn = Path(f.filename or "document").name
        if Path(fn).suffix.lower() not in SUPPORTED:
            raise HTTPException(400, f"unsupported file type: {fn} (supported: {', '.join(sorted(SUPPORTED))})")
        data = await f.read()
        if len(data) > MAX_UPLOAD:
            raise HTTPException(400, f"{fn} is larger than 15 MB")
        (d / _safe(re.sub(r"[^A-Za-z0-9_.\-]", "_", fn))).write_bytes(data)


@app.delete("/api/uploads/{sid}/files/{name}")
def remove_file(sid: str, name: str):
    f = _session_dir(sid) / _safe(name)
    if f.is_file():
        f.unlink()
    return _session_payload(sid)


@app.post("/api/uploads/demo/{demo}")
def demo_session(demo: str):
    src = DEMOS / _safe(demo)
    if not (src / "docs").is_dir():
        raise HTTPException(404, "unknown demo")
    sid = uuid.uuid4().hex[:12]
    shutil.copytree(src / "docs", UPLOADS / sid)
    write_json(UPLOADS / f"{sid}.meta.json", {"source": f"demo:{demo}", "brief": (src / "brief.md").read_text(encoding="utf-8").strip()})
    return _session_payload(sid)


@app.get("/api/uploads/{sid}")
def get_session(sid: str):
    return _session_payload(sid)


# ------------------------------------------------------------------ factory jobs
@app.post("/api/jobs")
def start_job(body: dict[str, Any]):
    brief = str(body.get("brief", "")).strip()
    sid = str(body.get("upload_id", ""))
    if not brief:
        raise HTTPException(400, "the brief is empty")
    d = _session_dir(sid)
    inv = _doc_inventory(d)
    parsed = [x for x in inv if x["status"] == "parsed"]
    if not parsed:
        raise HTTPException(400, "no parsed documents - upload at least one readable document")
    bad = [x["name"] for x in inv if x["status"] != "parsed"]
    if bad:
        raise HTTPException(400, f"remove the documents that failed to parse first: {', '.join(bad)}")
    meta = _read(UPLOADS / f"{sid}.meta.json") or {}
    name = str(body.get("name", "")).strip()
    slug = re.sub(r"[^a-z0-9]+", "-", (name or meta.get("source", "build").replace("demo:", "demo-")).lower()).strip("-")[:28] or "build"
    bid = f"{slug}-{dt.datetime.now().strftime('%m%d-%H%M%S')}"
    interactive = bool(body.get("interactive", True))
    inter = WebInteraction() if interactive else AutoInteraction()
    factory = Factory(Settings(), inter, RUNS / bid, log=None, tournament=bool(body.get("tournament", True)),
                      source=meta.get("source", "upload") + ("" if interactive else " (unattended)"))
    job_id = uuid.uuid4().hex[:10]
    job: dict[str, Any] = {"id": job_id, "kind": "build", "build": bid, "status": "running", "interaction": inter, "factory": factory,
                           "error": None, "result": None, "request": {"brief": brief, "upload_id": sid, "interactive": interactive,
                                                                    "tournament": bool(body.get("tournament", True)), "name": name}}
    _jobs[job_id] = job

    def work():
        try:
            job["result"] = factory.run(brief, d)
            job["status"] = "done"
        except Exception as e:  # noqa: BLE001
            job["status"] = "failed"
            job["error"] = f"{type(e).__name__}: {e}"
            job["trace"] = traceback.format_exc()[-2000:]

    threading.Thread(target=work, daemon=True).start()
    return {"job": job_id, "build": bid}


@app.get("/api/jobs")
def list_jobs():
    return [{"id": j["id"], "kind": j["kind"], "build": j["build"], "status": j["status"]} for j in _jobs.values()]


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str, since: int = 0):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, "job not found (the server may have restarted)")
    if job["kind"] == "reeval":
        return {k: job[k] for k in ("kind", "build", "status", "progress", "error", "result")} | {"events": job["events"][since:], "next": len(job["events"])}
    f: Factory = job["factory"]
    live = copy.deepcopy({k: v for k, v in f.live.items() if k != "iterations"})
    live["iterations"] = [{k: it[k] for k in ("iteration", "decision", "scores", "changes", "failure_categories", "score_before", "score_after")}
                          for it in f.live.get("iterations", [])]
    return {"kind": "build", "status": job["status"], "build": job["build"], "stages": list(f.stages.values()), "current": f.current,
            "events": f.events[since:], "next": len(f.events), "pending": getattr(job["interaction"], "pending", None),
            "error": job["error"], "usage": f.usage.snapshot(), "live": live, "request": job["request"],
            "result": job["result"]["scores"] if job["result"] else None}


@app.post("/api/jobs/{job_id}/respond")
def job_respond(job_id: str, body: dict[str, Any]):
    job = _jobs.get(job_id)
    if not job or job["kind"] != "build" or not isinstance(job["interaction"], WebInteraction):
        raise HTTPException(404, "no interactive build")
    if not job["interaction"].pending:
        raise HTTPException(409, "the build is not waiting for input")
    job["interaction"].respond(body.get("reply"))
    return {"ok": True}


@app.post("/api/brief/precheck")
def brief_precheck(body: dict[str, Any]):
    """Deterministic pre-check of a brief, before any model call: the same rules the guard and tool gate use."""
    from .guard import ACTION_HINTS, STYLE_RE
    from .textmatch import norm
    brief = str(body.get("brief", ""))
    low = norm(brief)
    risks = sorted({m.group(0) for h in ACTION_HINTS for m in [re.search(h, brief.lower())] if m})
    hints = [{"tool": n, "terms": sorted({t for t in s.evidence_terms if t in low})} for n, s in REGISTRY.items()]
    hints = [h for h in hints if h["terms"]]
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", brief.strip()) if s]
    style = sorted({m.group(0) for m in STYLE_RE.finditer(brief)})
    return {"words": len(brief.split()), "sentences": len(sentences), "needs_records_or_actions": risks,
            "tool_hints": hints, "style_terms": style}


# ------------------------------------------------------------------ tools
@app.get("/api/tools")
def tools():
    bs = [b for b in all_builds() if b["has_agent"]]
    out = []
    for name, spec in REGISTRY.items():
        attached = [b["id"] for b in bs if name in b["tools"]]
        calls = 0
        for b in bs:
            fin = _read(RUNS / b["id"] / "07_final_results.json") or {}
            calls += sum(1 for r in fin.get("results", {}).values() for c in r.get("tool_calls", []) if c["tool"] == name)
        rejected = []
        for b in bs:
            for d in _read(RUNS / b["id"] / "02_tool_selection.json") or []:
                if d["tool"] == name and not d["attach"]:
                    rejected.append({"build": b["id"], "rule": d["rule"]})
        out.append({"name": name, "label": TOOL_LABEL[name], "category": TOOL_CATEGORY[name], "description": spec.description,
                    "args": spec.args, "needed_when": spec.needed_when, "not_needed_when": spec.not_needed_when,
                    "evidence_terms": list(spec.evidence_terms), "requires_csv": spec.requires_csv, "status": "available",
                    "network": name == "weather", "attached_to": attached, "eval_calls": calls, "not_attached": rejected})
    return out


@app.post("/api/tools/{name}/try")
def try_tool(name: str, body: dict[str, Any]):
    """Run a registry tool directly (playground for the registry). csv_lookup needs a build whose tables it reads."""
    if name not in REGISTRY:
        raise HTTPException(404, "unknown tool")
    from .tools import ToolBox
    docs = []
    if name == "csv_lookup":
        bid = str(body.get("build", ""))
        if not bid:
            raise HTTPException(400, "choose a build with CSV documents")
        docs = load_folder(_build_dir(bid) / "knowledge")
    t0 = time.time()
    out = ToolBox([name], docs).run(name, body.get("args") or {})
    return {"result": out, "ms": int((time.time() - t0) * 1000)}


# ------------------------------------------------------------------ playground
def _agent_path(key: str) -> Path:
    if key.startswith("demo:"):
        p = DEMOS / _safe(key[5:]) / "human_baseline" / "agent.json"
    else:
        p = RUNS / _safe(key) / "agent.json"
    if not p.exists():
        raise HTTPException(404, "agent definition not found")
    return p


@app.get("/api/agents")
def agents():
    out = [{"key": b["id"], "title": b["agent"], "source": "factory", "status": b["status"], "score": b["score"], "tools": b["tools"]}
           for b in all_builds() if b["has_agent"] and b["status"] != "running"]
    for d in sorted(DEMOS.glob("*/human_baseline/agent.json")):
        a = _read(d) or {}
        out.append({"key": f"demo:{d.parent.parent.name}", "title": a.get("title"), "source": "hand-written baseline",
                    "status": None, "score": None, "tools": [t["name"] for t in a.get("tools", [])]})
    return out


@app.get("/api/agents/{key}/definition")
def agent_definition(key: str):
    d = _read(_agent_path(key))
    folder = _agent_path(key).parent / d["knowledge"].get("folder", "knowledge")
    d["_documents"] = [{"name": f.name, "size": f.stat().st_size} for f in sorted(folder.iterdir()) if f.is_file()] if folder.is_dir() else []
    return d


@app.post("/api/chat")
def chat(body: dict[str, Any]):
    key, question = str(body.get("agent", "")), str(body.get("question", "")).strip()
    if not question:
        raise HTTPException(400, "empty question")
    if not _llm.ping():
        raise HTTPException(503, f"model server unreachable at {settings.base_url} - start Ollama and retry")
    path = _agent_path(key)
    mtime = path.stat().st_mtime
    t0 = time.time()
    with _chat_lock:
        cached = _agents.get(key)
        if not cached or cached[0] != mtime:
            _agents[key] = (mtime, Agent.load(path, _llm))
        agent = _agents[key][1]
        history = [h for h in body.get("history", []) if isinstance(h, dict)][-6:]
        res = agent.answer(question, history)
    res["latency_ms"] = int((time.time() - t0) * 1000)
    return JSONResponse(res)


# ------------------------------------------------------------------ static (React build in web/dist, built from ui/)
DIST = WEB / "dist"


@app.get("/")
def index():
    from fastapi.responses import HTMLResponse, RedirectResponse
    if not (DIST / "index.html").exists():
        return HTMLResponse("<h3>UI not built</h3><p>Run <code>npm install && npm run build</code> in <code>ui/</code>. The API is up at /api.</p>", 503)
    return RedirectResponse("/app/")


if DIST.is_dir():
    app.mount("/app", StaticFiles(directory=DIST, html=True), name="app")
_ = STAGES
