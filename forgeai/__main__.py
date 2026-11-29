"""Command line entry point.

  python -m forgeai build   --brief demos/hr/brief.md --docs demos/hr/docs --out runs/hr [--auto]
  python -m forgeai chat    runs/hr/agent.json
  python -m forgeai ask     runs/hr/agent.json "How many days of annual leave do I get?"
  python -m forgeai regress --run runs/hr --docs demos/hr/docs_v2 --out runs/hr_regression
  python -m forgeai compare --run runs/hr --definition demos/hr/human_baseline/agent.json --out runs/hr_vs_human
  python -m forgeai serve   [--port 7860]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Settings


def _utf8() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


def cmd_build(a) -> int:
    from .interaction import AutoInteraction, CLIInteraction
    from .pipeline import Factory, load_brief

    s = Settings()
    brief = load_brief(a.brief) if Path(a.brief).exists() else a.brief
    inter = AutoInteraction() if a.auto else CLIInteraction()
    docs_path = Path(a.docs).resolve()
    source = f"demo:{docs_path.parent.name}" if "demos" in docs_path.parts else ("cli-auto" if a.auto else "cli")
    f = Factory(s, inter, a.out, log=print, tournament=not a.no_tournament, use_llm_judge=not a.no_llm_judge, source=source)
    res = f.run(brief, a.docs)
    sc = res["scores"]
    print(f"\nFinished. all {sc['all']['passed']}/{sc['all']['n']} · dev {sc['dev']['pass_rate']:.0%} · "
          f"holdout {sc['holdout'].get('pass_rate', 0):.0%}\nArtifacts: {res['out_dir']}  (start with REPORT.md)")
    return 0


def _print_answer(r) -> None:
    tag = "REFUSED" if r["refused"] else "answer"
    print(f"\n[{tag}] {r['answer']}")
    for c in r["tool_calls"]:
        print(f"   tool {c['label']}: {c['tool']}({json.dumps(c['args'])}) -> {c['result'][:160]}")
    used = [s for s in r["sources"] if s["label"] in r["citations"]]
    for s in used:
        print(f"   {s['label']}: {s['doc']}{' > ' + s['heading'] if s['heading'] else ''}")
    if r["contract"]["violations"]:
        print("   contract: " + "; ".join(r["contract"]["violations"]))


def cmd_chat(a) -> int:
    from .agent import Agent, describe
    from .llm import LLM

    agent = Agent.load(a.definition, LLM(Settings()))
    print(describe(agent.d))
    print("Type a question (empty line or 'exit' to quit).")
    history: list[dict[str, str]] = []
    while True:
        try:
            q = input("\nyou> ").strip()
        except EOFError:
            break
        if not q or q.lower() in {"exit", "quit"}:
            break
        r = agent.answer(q, history)
        _print_answer(r)
        history += [{"role": "user", "content": q}, {"role": "assistant", "content": r["answer"]}]
    return 0


def cmd_ask(a) -> int:
    from .agent import Agent
    from .llm import LLM

    agent = Agent.load(a.definition, LLM(Settings()))
    _print_answer(agent.answer(a.question))
    return 0


def cmd_regress(a) -> int:
    from .regression import regress

    out = regress(Settings(), Path(a.run), Path(a.docs), Path(a.out), log=print)
    print(f"\nRegression report: {out}")
    return 0


def cmd_compare(a) -> int:
    from .baseline import compare

    out = compare(Settings(), Path(a.run), Path(a.definition), Path(a.out), log=print)
    print(f"\nComparison report: {out}")
    return 0


def cmd_serve(a) -> int:
    import uvicorn

    uvicorn.run("forgeai.server:app", host=a.host, port=a.port, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    _utf8()
    p = argparse.ArgumentParser(prog="forgeai", description="ForgeAI - the agent that builds agents")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="run the factory on a brief and a document folder")
    b.add_argument("--brief", required=True, help="path to a brief file, or the brief text itself")
    b.add_argument("--docs", required=True, help="folder of documents (pdf, txt, md, csv, docx)")
    b.add_argument("--out", required=True, help="output run directory")
    b.add_argument("--auto", action="store_true", help="unattended: answer intake questions with stated assumptions")
    b.add_argument("--no-tournament", action="store_true", help="generate one system prompt instead of three")
    b.add_argument("--no-llm-judge", action="store_true", help="deterministic grading only")
    b.set_defaults(fn=cmd_build)
    c = sub.add_parser("chat", help="chat with any produced agent definition")
    c.add_argument("definition")
    c.set_defaults(fn=cmd_chat)
    q = sub.add_parser("ask", help="ask one question")
    q.add_argument("definition")
    q.add_argument("question")
    q.set_defaults(fn=cmd_ask)
    r = sub.add_parser("regress", help="documents changed: regenerate and re-run the old eval set")
    r.add_argument("--run", required=True)
    r.add_argument("--docs", required=True)
    r.add_argument("--out", required=True)
    r.set_defaults(fn=cmd_regress)
    m = sub.add_parser("compare", help="evaluate another (e.g. hand-written) definition on a run's eval set")
    m.add_argument("--run", required=True)
    m.add_argument("--definition", required=True)
    m.add_argument("--out", required=True)
    m.set_defaults(fn=cmd_compare)
    s = sub.add_parser("serve", help="web UI for the factory and the chat runner")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=7860)
    s.set_defaults(fn=cmd_serve)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
