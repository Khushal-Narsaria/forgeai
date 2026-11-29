"""Factory vs human baseline (stretch): run a hand-written definition on the factory's eval set with the
same judge, and show case by case where each one wins."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from .agent import Agent
from .config import Settings
from .judge import Judge, scorecard
from .llm import LLM
from .optimizer import classify
from .pipeline import run_eval, slim_results, write_json


def compare(settings: Settings, run_dir: Path, human_def_path: Path, out: Path, log: Callable[[str], None] = print) -> Path:
    evalset = json.loads((run_dir / "03_evalset.json").read_text(encoding="utf-8"))
    factory = json.loads((run_dir / "07_final_results.json").read_text(encoding="utf-8"))
    cases = evalset["cases"]
    llm = LLM(settings)
    judge = Judge(llm)
    judge.run_audit(cases, log=log)
    human = Agent.load(human_def_path, llm)
    grades, results = run_eval(human, cases, judge, log, "human baseline")
    fg = {g["case_id"]: g for g in factory["grades"]}
    hg = {g["case_id"]: g for g in grades}
    rows = []
    for c in cases:
        f, h = bool(fg[c["id"]]["passed"]), bool(hg[c["id"]]["passed"])
        who = "both" if f and h else "factory only" if f else "human only" if h else "neither"
        rows.append({"case_id": c["id"], "type": c["type"], "question": c["question"], "factory": f, "human": h, "winner": who,
                     "factory_cause": None if f else classify(fg[c["id"]])[0],  # type: ignore[index]
                     "human_cause": None if h else classify(hg[c["id"]])[0]})  # type: ignore[index]
    sf, sh = scorecard(factory["grades"]), scorecard(grades)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "comparison.json", {"factory": sf, "human": sh, "cases": rows, "human_grades": grades,
                                         "human_results": slim_results(results)})

    def p(x):
        return "-" if x is None else f"{x:.0%}"

    def line(name, s):
        return (f"| {name} | {s['passed']}/{s['n']} ({p(s['pass_rate'])}) | {p(s['answerable_correct'])} | {p(s['grounded_rate'])} | "
                f"{p(s['refusal_accuracy'])} | {s['over_refusals']} | {', '.join(f'{k} {v}' for k, v in s['by_type'].items())} |")

    md = ["# Factory vs hand-written baseline", "",
          f"Same eval set ({len(cases)} cases from `{run_dir.as_posix()}/03_evalset.json`), same judge, same model.", "",
          "| Agent | Pass | Answer correct | Grounded | Refusal acc. | Over-refusals | By type |", "|---|---|---|---|---|---|---|",
          line("Factory (final)", sf), line("Human baseline", sh), "",
          f"Factory wins {sum(r['winner']=='factory only' for r in rows)} case(s), human wins {sum(r['winner']=='human only' for r in rows)}, "
          f"both pass {sum(r['winner']=='both' for r in rows)}, both fail {sum(r['winner']=='neither' for r in rows)}.", "",
          "## Cases where they differ", "", "| Case | Type | Winner | Loser's failure | Question |", "|---|---|---|---|---|"]
    for r in rows:
        if r["winner"] in ("factory only", "human only"):
            cause = r["human_cause"] if r["winner"] == "factory only" else r["factory_cause"]
            md.append(f"| {r['case_id']} | {r['type']} | {r['winner']} | {cause} | {r['question'][:100].replace('|','/')} |")
    (out / "COMPARISON.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return out / "COMPARISON.md"

