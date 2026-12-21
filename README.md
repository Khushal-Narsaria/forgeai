# ForgeAI · Building and evaluating document agents

[Quick start](#quick-start) · [Screenshots](#screenshots) · [Portfolio](https://khushal-narsaria.github.io/)

Compare the HR agent’s first evaluation with its regression report. Four answers changed after the source documents changed. The report traces those differences to outdated test expectations.

Built by Khushal Narsaria for the OceanAI Junior GenAI Engineer assignment.

ForgeAI takes a one-paragraph brief and a folder of documents, and produces a working, tested agent without anyone touching it. The agent comes with a system prompt, retrieval settings, the tools it needs and nothing else, an output contract, and an eval set generated from the documents. The factory then grades that agent, fixes what fails in at most three targeted steps, and writes a report that says what still breaks.

Every stage runs on **`qwen2.5:3b` through Ollama**, a small and imperfect local model. Most of the design is about not trusting it: each claim the model makes that can be checked is checked by code.

```
brief + docs ─▶ 1 intake (≤5 questions) ─▶ 2 groundability guard ─▶ human checkpoint
            ─▶ 3 generate (prompt ×3, tools, retrieval, contract) ─▶ 4 eval set (verified)
            ─▶ 5 judge audit ─▶ prompt tournament ─▶ 6 critic/optimiser ×≤3 ─▶ 7 report
                                                    8 generic chat runner (CLI + web) loads any agent.json
```

## Screenshots

All taken from the running app with the committed demo builds (no mock data).

| | |
|---|---|
| **Factory Overview** ![](docs/screenshots/01-overview.png) | **New Agent Build** (11 real stages) ![](docs/screenshots/02-new-build.png) |
| **Evaluation Lab** ![](docs/screenshots/05-evaluation-lab.png) | **Optimization Trace** ![](docs/screenshots/06-optimization-trace.png) |
| **Agent Configurations: tool decisions** ![](docs/screenshots/07-agent-config.png) | **Agent Playground** ![](docs/screenshots/08-playground.png) |
| **Build History** ![](docs/screenshots/03-build-history.png) | **Final report** ![](docs/screenshots/04-build-report.png) |
| **Tool Registry** ![](docs/screenshots/09-tool-registry.png) | **Regression mode** ![](docs/screenshots/10-regression.png) |

## Quick start

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama pull qwen2.5:3b
```

Run the factory on any brief and folder. `--auto` is the unattended mode used at the review:

```powershell
.\.venv\Scripts\python.exe -m forgeai build --brief path\to\brief.txt --docs path\to\folder --out runs\review --auto
```

Drop `--auto` for the CLI dialogue, where you answer the clarifying questions and approve or edit the requirements. Then talk to the result:

```powershell
.\.venv\Scripts\python.exe -m forgeai chat runs\review\agent.json
```

### The workbench UI

```powershell
.\.venv\Scripts\python.exe -m forgeai serve
```

Open http://127.0.0.1:7860. The built UI ships in `web/dist`, so no Node is needed to run it. It's an engineering workbench, not a chatbot page:

| Page | What it does (all backed by real API calls) |
|---|---|
| Factory Overview | Build counts by status, average score and iterations, recent builds, and an activity feed read from each build's `stages.json` |
| New Agent Build | Brief + uploads (parsed on upload: size, words, chunks, preview, remove) and a deterministic brief pre-check. Then the live 11-stage pipeline, clarifying questions and the approval form (human checkpoint), with requirements, groundability evidence, tools, evals and a filterable log as they are produced. Errors show the failing stage and offer a retry |
| Build History | Search and filters; build inspection with requirements, document inventory and preview, agent.json, the generated eval set (with rejected candidates), results, optimization log, report and files; zip export |
| Evaluation Lab | Category, pass and grounding/correctness/refusal metrics; test table; a per-case drawer with expected facts, retrieved chunks, every judgment, failure class and the disputed-test audit; **re-run evaluation** against the current definition |
| Optimization Trace | Prompt tournament; per iteration: failures, diagnosis, targeted change, score before→after, kept or reverted |
| Agent Configurations | System prompt (edit, save, restore the factory version), requirements, retrieval, tool decisions, output contract, evaluation settings; download agent.json |
| Agent Playground | Generic runner on any agent.json: citations you can expand, tool calls, contract status, latency |
| Tool Registry | The four tools, why each build did or didn't get them, how often evals called them, and a "try it" runner |

Ctrl+K opens a command palette for pages and builds. To change the UI: `cd ui; npm install; npm run dev` (port 5180, proxies `/api`), then `npm run build`.

Built with React + Vite + Tailwind, **shadcn/ui** on **Radix** primitives, **Sonner** (toasts), **Vaul** (inspection drawers), **cmdk** (command palette) and **NumberFlow** (live KPI numbers). Decorative animation libraries were left out on purpose: every animation corresponds to real work (a running stage, a live number).

Reproduce every committed artifact: `scripts\run_demos.ps1`. Unit tests (no model needed): `.\.venv\Scripts\python.exe -m pytest -q`.

## The nine requirements: where each one lives

| # | Requirement | Implementation | Evidence in each run folder |
|---|---|---|---|
| 1 | Intake interviewer | [`intake.py`](forgeai/intake.py): profiles the docs, asks at most 5 questions (hard cap in code), writes requirements. Unattended runs use the interviewer's own conservative default, labelled `assumption`. | `01_requirements.json/.md` |
| 2 | Groundability guard | [`guard.py`](forgeai/guard.py): every topic and every request in the brief is checked against retrieved passages *before* generation. A "supported" verdict needs a quote that is verified to exist; personal records, live systems and predictions are caught by rule. Unsupported asks move to must-refuse and are flagged. | `01_requirements.md` → Groundability check |
| 3 | Agent generator | [`generator.py`](forgeai/generator.py): retrieval/chunking chosen from document statistics (with the reason recorded), tools from the registry, three prompt candidates, JSON output contract. | `agent.json`, `02_tool_selection.json`, `02_prompt_candidates.json` |
| 4 | Eval generator | [`evalgen.py`](forgeai/evalgen.py) + [`prompts/eval_*.md`](prompts): ≥20 cases covering answerable, multi-document, ambiguous rewrites, out-of-scope, tool arithmetic, and CSV lookups. Every case is verified, and rejects are logged with reasons. | `03_evalset.json` (`cases`, `rejected`) |
| 5 | Judge | [`judge.py`](forgeai/judge.py): deterministic fact, number and refusal checks first. The LLM judge is only used for paraphrases, is defended against position, verbosity and self-preference bias, and must pass a calibration audit each run. | `04_judge_audit.json` |
| 6 | Critic–optimiser | [`optimizer.py`](forgeai/optimizer.py): rule-based root cause per failure (retrieval miss / hallucination / wrong refusal / prompt defect), then a playbook of *targeted* fixes. A fix is kept only if the dev score does not drop, and it is reverted otherwise. Max 3 iterations. | `06_iteration_log.md/.json`, `iterations/iter_N.json` |
| 7 | Honest reporting | [`report.py`](forgeai/report.py) + [`dispute.py`](forgeai/dispute.py): score with 95% CI, dev vs held-out, every remaining failure with its cause, a disputed-test audit, how far to trust the numbers, and cost. | `REPORT.md`, `scorecard.json`, `08_disputed_tests.json` |
| 8 | Runnable product | [`agent.py`](forgeai/agent.py) is a generic runtime for any `agent.json`: CLI `chat`/`ask`, and the web chat runner. | `agent.json` + `knowledge/` |
| 9 | Two demonstrations | HR policy assistant (leave policy, employee handbook, HR FAQ; 3 PDFs) and ship-spares procurement assistant (catalogue CSV + 4 PDFs), committed in full. | [`runs/hr`](runs/hr), [`runs/spares`](runs/spares) |

## Results of the two committed runs

| Run | Tools attached | Eval cases | Strict score | 95% CI | Dev / held-out | Notes |
|---|---|---|---|---|---|---|
| [HR policy](runs/hr/REPORT.md) | none (0/4) | 22 | **22/22 (100%)** | 85–100% | 100% / 100% | "salary details" flagged unsupported; "leave balance" capped at *partial* (the FAQ says where to find it, not the value) |
| [Spares procurement](runs/spares/REPORT.md) | csv_lookup, calculator, current_date (3/4) | 22 | **21/22 (95%)** | 78–99% | 100% / 75% | The one failure is audited as a *test error*: the docs do answer that "must refuse" question. Flagged "predict part failure" |
| [Factory vs hand-written HR agent](runs/hr_vs_human/COMPARISON.md) | | 22 | factory 22/22 vs human 20/22 | | | Factory wins one ambiguous and one multi-document case, loses none |
| [Regression: HR docs v2](runs/hr_regression/REGRESSION.md) | | 22 | 18/22 | | | 0 real regressions; all 4 drops are **stale tests**: the documents changed (21→24 leave days etc.) and the agent correctly gave the new value |

Each `REPORT.md` says what still fails and why. **A 100% here is not "the agent is perfect".** It means it passed 21 verified cases, and with that sample the 95% interval still runs down to 84%. Getting there took mostly making the *tests* honest, not tuning the agent: earlier runs scored 64–86%, and reading every case showed many failures were bad tests (a question about working from another *city* scored against the 20-day *country* rule; "What is the supplier code?" with no part named; "explain the hybrid policy" labelled must-refuse). The generator now rejects those, and every rejection is logged in `03_evalset.json → rejected`.

## Checks that catch the pipeline lying

The brief says to distrust your own pipeline. These are the places ForgeAI does that, each in code rather than in a prompt:

- **Quotes are verified.** When the guard or the judge cites text, it must really exist in the passage or answer (`textmatch.quote_in`). Otherwise the verdict is downgraded.
- **Eval facts are verbatim, relevant and re-derived.** A key fact must be a substring of its source excerpt, must not leak into the question, must share vocabulary with the question, and is tested by only one original case. An independent re-answer from the same excerpt must reproduce it. The first runs showed why this matters: the generator once paired "What is the restocking fee?" with the fact "14 days".
- **Out-of-scope tests must be fair.** A generated "must refuse" question is dropped if the documents look like they answer it: lexical overlap, a guard verdict, or a grounded re-answer from the top passages.
- **Questions must match their facts.** A distinctive word in the question that's in the excerpt but not in the fact's own sentence means the question is about something else, so the case is rejected. Questions that name nothing ("What is the supplier code?") and two-part questions with one fact are rejected too.
- **Tests can be wrong, so failures are audited.** Each failing case with a grounded, cited answer is re-checked: answer tests by a two-order "which answer is correct per the source?" vote, refusal tests by a verified-quote guard check on what the agent cited. Disputed tests are reported next to the strict score and never dropped from it (`08_disputed_tests.json`).
- **Regression mode tells stale tests from regressions.** The check uses exact text, so "21 working days" is not "still present" just because "within 21 days" is. It also lists every changed sentence that no test covers.
- **The judge is audited every run.** Known-good and known-bad controls (embedded fact, swapped fact, a wrong number buried in padding) run in both orders. During development the 3B judge flipped its verdict with the order, so a "yes" now only counts when its quoted span is verified in the answer and carries the fact's numbers. If the judge scores under 85% on the controls, it is switched off.
- **Generated prompts are checked.** The 3B model sometimes echoed the requirements back instead of writing a prompt. Drafts are rejected on structural checks, and a deterministic template is the fallback.
- **The optimiser can't cheat.** About 25% of cases are held out and never shown to it. A prompt patch containing an expected answer, a number, or eval-question wording is rejected by `leak_check`. A reverted patch can't come back.
- **Tools need two votes.** The model's vote must come with a quote from the brief, *and* lexical evidence in what was asked for; rejected requests can't pull a tool in. On the HR brief the result is no tools at all.
- **Runtime number check.** Every number in an answer must appear in the retrieved sources or tool results; otherwise it is a contract violation, and the optimiser can turn the check into a hard block.

## Stretch goals

| Goal | Status |
|---|---|
| Prompt tournament | ✅ three styles (strict / stepwise / helpdesk), winner picked on dev only. See *Prompt tournament* in each report. |
| Budget enforcement | ✅ token and time budget per run (`FORGE_MAX_TOKENS`, `FORGE_MAX_MINUTES`); early stop after two iterations that each gain under 2 points on dev. |
| Human checkpoint | ✅ CLI (`y` / edit field / abort) and web (editable requirements form). `--auto` records "auto-approved" instead. |
| Factory vs human baseline | ✅ [`demos/hr/human_baseline/agent.json`](demos/hr/human_baseline/agent.json), written by hand, scored on the same eval set: [`runs/hr_vs_human/COMPARISON.md`](runs/hr_vs_human/COMPARISON.md) |
| Regression mode | ✅ `forgeai regress`: documents change (HR v2 has five known edits), the agent is regenerated, and the old eval set is re-run. It separates real regressions from tests made stale by the document change: [`runs/hr_regression/REGRESSION.md`](runs/hr_regression/REGRESSION.md) |
| UI and hosting | ✅ workbench UI (React + shadcn/ui, served by FastAPI). The two-stage Dockerfile is ready for Hugging Face Spaces / Render. Hosted, it needs an OpenAI-compatible model endpoint (`FORGE_PROVIDER=openai`, `FORGE_BASE_URL`, `FORGE_API_KEY`, `FORGE_MODEL`). |

## An extra unseen brief

[`examples/port`](examples/port) is a third brief I didn't tune anything on: a terminal operations guide in Markdown, plus a request that needs live weather. In testing, the factory attached exactly `weather` + `current_date` (no CSV lookup, no calculator), built 20 verified cases from one document, and its report noted that live-data tools can't be covered by fixed evals. Try it:

```powershell
.\.venv\Scripts\python.exe -m forgeai build --brief examples\port\brief.md --docs examples\port\docs --out runs\port --auto
```

## Tool registry

`csv_lookup` (rows from the agent's own CSVs), `calculator` (safe AST evaluator), `weather` (open-meteo, no key), `current_date`. Each tool states when it is and isn't needed. The guard and generator also catch requests no tool can serve, such as failure prediction, payroll, or booking.

## Repository layout

```
forgeai/      the factory (one module per stage) + generic agent runtime + web server
prompts/      every prompt the factory uses, including the eval-generation prompts
demos/        briefs, documents, synthesis prompts (SYNTHESIS.md), hand-written baseline
runs/         committed artifacts of the demo runs, regression run and baseline comparison
ui/           workbench source (React + Vite + shadcn/ui)
web/dist/     built workbench, served by FastAPI at /app/
tests/        deterministic unit tests
```

## Known limitations

- BM25 retrieval is lexical. Informal paraphrases that share few words with the documents are the main source of retrieval misses; the optimiser's query rewrite only partly fixes this.
- The same small model writes the eval questions, answers them and helps judge them. The verification layers reduce this, but the eval set still leans toward phrasing the model finds easy.
- Live-data tools (`weather`, `current_date`) are attached when needed, but generated evals can't cover them, because their answers change daily.
- With about 25 cases per run, differences of a few points between iterations are noise. The report prints the confidence interval for that reason.
