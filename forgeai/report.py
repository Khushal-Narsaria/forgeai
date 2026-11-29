"""Stage 7: honest reporting."""
from __future__ import annotations

from collections import Counter
from typing import Any

from .optimizer import classify


def pct(x: float | None) -> str:
    return "-" if x is None else f"{x*100:.0f}%"


def _cell(s: Any, n: int = 110) -> str:
    s = str(s).replace("|", "/").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def iteration_markdown(iterations: list[dict[str, Any]]) -> str:
    out = ["# Iteration log", ""]
    for it in iterations:
        sc = it["scores"]
        out.append(f"## Iteration {it['iteration']} - {it['status']}")
        out.append(f"dev {sc['dev']['passed']}/{sc['dev']['n']} ({pct(sc['dev']['pass_rate'])}) · "
                   f"holdout {sc['holdout'].get('passed',0)}/{sc['holdout'].get('n',0)} ({pct(sc['holdout'].get('pass_rate'))}) · "
                   f"all {sc['all']['passed']}/{sc['all']['n']} ({pct(sc['all']['pass_rate'])})")
        if it.get("failure_categories"):
            out.append("\nDev failures going in: " + ", ".join(f"{k} x{v}" for k, v in it["failure_categories"].items()))
        for ch in it.get("changes", []):
            if ch.get("rejected"):
                out.append(f"- ✗ **rejected** ({ch.get('category')}): {ch['change']}")
                continue
            out.append(f"- **{ch['change']}**  \n  category: `{ch['category']}` · why: {ch.get('why','')}  \n"
                       f"  targeted cases: {', '.join(ch['addresses'])} · fixed: {', '.join(ch.get('fixed', [])) or 'none'}")
        if it.get("broke"):
            out.append(f"- regressions caused: {', '.join(it['broke'])}")
        if it.get("score_before") is not None:
            out.append(f"\nDev score before {pct(it['score_before'])} -> after {pct(it['score_after'])} => **{it['decision']}**")
        out.append("")
    return "\n".join(out)


def build_report(ctx: dict[str, Any]) -> str:
    req, d = ctx["requirements"], ctx["definition"]
    final = ctx["final_grades"]
    results = ctx["final_results"]
    cases = {c["id"]: c for c in ctx["evalset"]["cases"]}
    sc_all, sc_dev, sc_hold = ctx["final_scores"]["all"], ctx["final_scores"]["dev"], ctx["final_scores"]["holdout"]
    iters = ctx["iterations"]

    lines = [f"# ForgeAI report - {d['title']}", ""]
    lines.append(f"**Result: {sc_all['passed']}/{sc_all['n']} eval cases pass ({pct(sc_all['pass_rate'])}, 95% CI "
                 f"{pct(sc_all['ci95'][0])}-{pct(sc_all['ci95'][1])}).** Dev {pct(sc_dev['pass_rate'])}, "
                 f"held-out {pct(sc_hold.get('pass_rate'))} (the optimiser never saw held-out failures).")
    lines.append("")
    lines.append(f"Stopped because: {ctx['stop_reason']}. Model: `{ctx['model']}` (judge: `{ctx['judge_model']}`).")
    lines.append("")

    # ---- what was built
    lines += ["## What the factory built", ""]
    tools = d.get("tools", [])
    lines.append(f"- **Tools attached ({len(tools)}/{len(ctx['tool_decisions'])}):** " +
                 (", ".join(f"`{t['name']}`" for t in tools) or "none"))
    for td in ctx["tool_decisions"]:
        lines.append(f"  - `{td['tool']}`: {'attached' if td['attach'] else 'not attached'} - {td['rule']}")
    r, ch = d["knowledge"]["retrieval"], d["knowledge"]["chunking"]
    lines.append(f"- **Retrieval:** BM25, top_k={r['top_k']}, query rewrite {'on' if r.get('query_rewrite') else 'off'}, "
                 f"low-evidence threshold {r.get('min_score') or 'off'}; chunks of {ch['chunk_words']} words ({ch['overlap_words']} overlap).")
    lines.append(f"- **System prompt:** style `{ctx.get('prompt_style','?')}` + {len(d.get('prompt_patches', []))} targeted patch(es).")
    lines.append(f"- **Output contract:** JSON {{answer, citations, refused}}; number check {'enforced' if d['output_contract'].get('enforce_number_check') else 'reported only'}.")
    lines.append("")

    # ---- groundability
    flags = req.get("groundability", {}).get("flags", [])
    lines += ["## Groundability flags (raised before generation)", ""]
    lines += [f"- {f}" for f in flags] or ["- none: every requested topic had document evidence"]
    lines.append("")

    # ---- tournament
    if ctx.get("tournament"):
        lines += ["## Prompt tournament", "", "| Candidate | Dev pass | Held-out pass | Grounded | Words | |", "|---|---|---|---|---|---|"]
        for t in ctx["tournament"]:
            lines.append(f"| {t['style']} | {pct(t['dev']['pass_rate'])} | {pct(t['holdout'].get('pass_rate'))} | "
                         f"{pct(t['all'].get('grounded_rate'))} | {t['words']} | {'**winner**' if t['winner'] else ''} |")
        lines.append("\nWinner chosen on dev score only (ties: grounded rate, then shorter prompt).\n")

    # ---- scorecard
    lines += ["## Scorecard per iteration", "",
              "| Iter | Decision | Dev | Held-out | All | Answer correct | Grounded | Refusal acc. | Over-refusals |",
              "|---|---|---|---|---|---|---|---|---|"]
    for it in iters:
        s = it["scores"]
        lines.append(f"| {it['iteration']} | {it['decision']} | {pct(s['dev']['pass_rate'])} | {pct(s['holdout'].get('pass_rate'))} | "
                     f"{pct(s['all']['pass_rate'])} | {pct(s['all']['answerable_correct'])} | {pct(s['all']['grounded_rate'])} | "
                     f"{pct(s['all']['refusal_accuracy'])} | {s['all']['over_refusals']} |")
    lines.append(f"\nBy case type (final): " + ", ".join(f"{k} {v}" for k, v in sc_all["by_type"].items()))
    lines.append("")

    # ---- changes
    lines += ["## Changes made by the optimiser", ""]
    any_change = False
    for it in iters[1:]:
        for c in it.get("changes", []):
            any_change = True
            state = "rejected" if c.get("rejected") else it["decision"]
            lines.append(f"- iter {it['iteration']} [{state}] `{c.get('category')}`: {c['change']}"
                         + (f" - fixed {len(c.get('fixed', []))}/{len(c.get('addresses', []))} targeted" if not c.get("rejected") else ""))
    if not any_change:
        lines.append("- none")
    lines.append("")

    # ---- remaining failures
    fails = [g for g in final if not g["passed"]]
    lines += [f"## What still fails, and why ({len(fails)} case(s))", ""]
    if fails:
        cat_count = Counter(classify(g)[0] for g in fails)  # type: ignore[index]
        lines.append("Root causes: " + ", ".join(f"**{k}** x{v}" for k, v in cat_count.most_common()))
        lines += ["", "| Case | Type | Split | Root cause | Question | What happened |", "|---|---|---|---|---|---|"]
        for g in fails:
            cat, rule = classify(g)  # type: ignore[misc]
            ans = results[g["case_id"]]["answer"]
            lines.append(f"| {g['case_id']} | {g['type']} | {g['split']} | {cat} | {_cell(cases[g['case_id']]['question'], 90)} | "
                         f"{_cell(g['reason'], 80)} - answer: \"{_cell(ans, 90)}\" |")
        lines.append("")
        lines.append(_explain(cat_count))
    else:
        lines.append("No failing cases. Treat this with suspicion: see the caveats below.")
    lines.append("")

    # ---- disputed tests
    disputes = ctx.get("disputes") or []
    if disputes:
        nd = sum(d["disputed"] for d in disputes)
        lines += ["## Could the tests be wrong?", "",
                  "Every failing case with a grounded, cited answer was re-checked. Answer tests: \"is the expected fact or the agent's answer "
                  "correct per the source excerpt?\", asked twice with the two answers swapped; disputed only if both orders side with the agent. "
                  "Refusal tests: the guard must find a verified quote that answers the question in the passages the agent cited. "
                  f"**{nd} of {len(disputes)} audited failure(s) look like test errors.** The headline score above stays strict; if those tests "
                  f"are wrong, the score would be {pct(sc_all.get('pass_rate_if_disputed_tests_are_wrong'))}.", "",
                  "| Case | Question | Expected | Agent said | Votes | Verdict |", "|---|---|---|---|---|---|"]
        for d in disputes:
            lines.append(f"| {d['case_id']} | {_cell(d['question'], 80)} | {_cell('; '.join(d['expected']), 40)} | {_cell(d['answer'], 90)} | "
                         f"{', '.join(d['votes'])} | {'**disputed**' if d['disputed'] else 'test stands'} |")
        lines.append("")

    # ---- trust
    ev = ctx["evalset"]
    rej = Counter(r["type"] + ": " + r["reason"] for r in ev["rejected"])
    audit = ctx["judge_audit"]
    lines += ["## How far to trust these numbers", ""]
    lines.append(f"- **Eval set:** {len(ev['cases'])} generated cases ({', '.join(f'{k} {v}' for k, v in ev['counts'].items())}); "
                 f"{len(ev['rejected'])} candidates were thrown away by verification:")
    lines += [f"  - {v} x {k}" for k, v in rej.most_common(6)]
    if audit.get("controls"):
        lines.append(f"- **Judge audit:** LLM judge scored {pct(audit['accuracy'])} on {audit['controls']} known-answer controls "
                     f"({', '.join(f'{k} {v}' for k, v in audit['by_kind'].items())}) -> {audit['reason']}.")
    else:
        lines.append(f"- **Judge:** {audit.get('reason','deterministic only')}.")
    llm_used = sum(1 for g in final for fc in g.get("fact_checks", []) if fc["how"].startswith("llm"))
    det = sum(1 for g in final for fc in g.get("fact_checks", []) if fc["how"].startswith("deterministic"))
    lines.append(f"- **Grading mix (final run):** {det} fact checks settled by string/number matching, {llm_used} needed the LLM judge.")
    lines.append(f"- **Sample size:** with n={sc_all['n']} the 95% interval is {pct(sc_all['ci95'][0])}-{pct(sc_all['ci95'][1])}; "
                 "differences of a few points between iterations are within noise.")
    lines.append("- The eval questions were written by the same small model that runs the agent, so they skew toward phrasing it finds easy; "
                 "the ambiguous and multi-document cases are the more honest signal.")
    lines.append("- Out-of-scope cases test refusal only at the topic level; they cannot prove the agent never over-answers in the wild.")
    live = [t["name"] for t in d.get("tools", []) if t["name"] in ("weather", "current_date")]
    if live:
        lines.append(f"- Live-data tools ({', '.join(live)}) are attached but not covered by generated evals: their answers change "
                     "daily, so no fixed expected fact exists. They were exercised only through tool-planning in the runs above.")
    if len(ev["cases"]) < 20:
        lines.append(f"- ⚠ **Only {len(ev['cases'])} cases survived verification (target ≥20).** The documents were too small or the "
                     "generator too unreliable for more; the score above rests on fewer cases than required.")
    if ev["counts"].get("multi_doc", 0) == 0:
        lines.append("- No multi-document cases could be generated (single document, or no verified cross-document question).")
    lines.append("")

    # ---- cost
    u = ctx["usage"]
    lines += ["## Cost", "", f"{u['total_tokens']:,} tokens, {u['elapsed_s']/60:.1f} min wall-clock.", "",
              "| Stage | Calls | Cached | Prompt tok | Completion tok | Seconds |", "|---|---|---|---|---|---|"]
    for k, v in u["by_stage"].items():
        lines.append(f"| {k} | {int(v['calls'])} | {int(v['cached'])} | {int(v['prompt']):,} | {int(v['completion']):,} | {v['seconds']:.0f} |")
    return "\n".join(lines) + "\n"


def _explain(cats: Counter) -> str:
    notes = {
        "retrieval_miss": "**Retrieval misses** - the passage with the answer never reached the model. BM25 is lexical, so paraphrased or "
                          "informal questions that share few words with the document are the usual cause; an embedding retriever would help.",
        "hallucination": "**Hallucinations** - the answer stated figures not present in the cited sources (caught by the number check).",
        "wrong_refusal": "**Wrong refusals** - either declining a question the documents answer (small models are cautious when the answer "
                         "is spread over two passages) or answering a question it should decline because a related passage looked relevant.",
        "prompt_defect": "**Prompt defects** - the right passage was retrieved but the answer dropped or mangled a key fact, or broke the "
                         "citation contract. These are the cases a larger model fixes most cheaply.",
    }
    return "\n\n".join(notes[k] for k in cats if k in notes)
