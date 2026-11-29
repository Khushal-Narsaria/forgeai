# ForgeAI report - HR Policy Assistant for Shore Staff in Mumbai and Singapore

**Result: 22/22 eval cases pass (100%, 95% CI 85%-100%).** Dev 100%, held-out 100% (the optimiser never saw held-out failures).

Stopped because: all dev cases pass. Model: `qwen2.5:3b` (judge: `qwen2.5:3b`).

## What the factory built

- **Tools attached (0/4):** none
  - `csv_lookup`: not attached - no CSV documents, so a CSV lookup has nothing to read
  - `calculator`: not attached - not needed
  - `weather`: not attached - nothing in the brief mentions weather or sea/port conditions
  - `current_date`: not attached - not needed
- **Retrieval:** BM25, top_k=5, query rewrite off, low-evidence threshold off; chunks of 110 words (20 overlap).
- **System prompt:** style `stepwise` + 0 targeted patch(es).
- **Output contract:** JSON {answer, citations, refused}; number check reported only.

## Groundability flags (raised before generation)

- 'leave balance' is only partly covered by the documents; answers will be limited to what is written.
- 'salary details' is requested but the documents cannot support it: needs an action or a private system ('salary details'), which no document or registry tool provides. The agent will be told to decline it instead of guessing.
- 'travel and expense claims' is only partly covered by the documents; answers will be limited to what is written.

## Prompt tournament

| Candidate | Dev pass | Held-out pass | Grounded | Words | |
|---|---|---|---|---|---|
| strict | 89% | 100% | 100% | 150 |  |
| stepwise | 100% | 100% | 100% | 119 | **winner** |
| helpdesk | 89% | 100% | 100% | 150 |  |

Winner chosen on dev score only (ties: grounded rate, then shorter prompt).

## Scorecard per iteration

| Iter | Decision | Dev | Held-out | All | Answer correct | Grounded | Refusal acc. | Over-refusals |
|---|---|---|---|---|---|---|---|---|
| 0 | baseline | 100% | 100% | 100% | 100% | 100% | 100% | 0 |

By case type (final): ambiguous 4/4, answerable 11/11, multi_doc 3/3, out_of_scope 4/4

## Changes made by the optimiser

- none

## What still fails, and why (0 case(s))

No failing cases. Treat this with suspicion: see the caveats below.

## How far to trust these numbers

- **Eval set:** 22 generated cases (answerable 11, multi_doc 3, ambiguous 4, out_of_scope 4); 59 candidates were thrown away by verification:
  - 20 x out_of_scope: malformed or duplicate
  - 10 x answerable: no key fact survived verification
  - 7 x answerable: question vague, malformed or mentions the document
  - 3 x out_of_scope: documents may answer it (guard verdict), so it is not a fair refusal test
  - 3 x out_of_scope: re-answering from the top passages produced an answer, so it is not a fair refusal test
  - 2 x answerable: self-check: re-answering from the excerpt did not produce the expected fact
- **Judge audit:** LLM judge scored 100% on 17 known-answer controls (positive 6/6, wrong fact 6/6, verbose + wrong number 5/5) -> passed calibration.
- **Grading mix (final run):** 23 fact checks settled by string/number matching, 0 needed the LLM judge.
- **Sample size:** with n=22 the 95% interval is 85%-100%; differences of a few points between iterations are within noise.
- The eval questions were written by the same small model that runs the agent, so they skew toward phrasing it finds easy; the ambiguous and multi-document cases are the more honest signal.
- Out-of-scope cases test refusal only at the topic level; they cannot prove the agent never over-answers in the wild.

## Cost

115,071 tokens, 0.8 min wall-clock.

| Stage | Calls | Cached | Prompt tok | Completion tok | Seconds |
|---|---|---|---|---|---|
| intake | 2 | 2 | 1,579 | 278 | 0 |
| guard | 4 | 4 | 2,915 | 212 | 0 |
| generate | 8 | 1 | 3,835 | 1,222 | 15 |
| evalgen | 88 | 88 | 34,831 | 3,478 | 0 |
| judge | 34 | 34 | 5,024 | 522 | 0 |
| agent | 66 | 22 | 59,085 | 2,090 | 32 |
