# ForgeAI report - Vessel Superintendents and Purchasing Team Assistant

**Result: 21/22 eval cases pass (95%, 95% CI 78%-99%).** Dev 100%, held-out 75% (the optimiser never saw held-out failures).

Stopped because: all dev cases pass. Model: `qwen2.5:3b` (judge: `qwen2.5:3b`).

## What the factory built

- **Tools attached (3/4):** `csv_lookup`, `calculator`, `current_date`
  - `csv_lookup`: attached - model asked for it and the brief supports it
  - `calculator`: attached - model asked for it and the brief supports it
  - `weather`: not attached - nothing in the brief mentions weather or sea/port conditions
  - `current_date`: attached - model asked for it and the brief supports it
- **Retrieval:** BM25, top_k=6, query rewrite on, low-evidence threshold off; chunks of 110 words (20 overlap).
- **System prompt:** style `strict` + 0 targeted patch(es).
- **Output contract:** JSON {answer, citations, refused}; number check reported only.

## Groundability flags (raised before generation)

- 'check prices' is only partly covered by the documents; answers will be limited to what is written.
- 'find spare parts' is only partly covered by the documents; answers will be limited to what is written.
- 'total order cost' is only partly covered by the documents; answers will be limited to what is written.
- 'part failure prediction' is requested but the documents cannot support it: needs an action or a private system ('predict'), which no document or registry tool provides. The agent will be told to decline it instead of guessing.
- 'predict when a part is going to fail' is requested but the documents cannot support it: needs an action or a private system ('predict'), which no document or registry tool provides. The agent will be told to decline it instead of guessing.

## Prompt tournament

| Candidate | Dev pass | Held-out pass | Grounded | Words | |
|---|---|---|---|---|---|
| strict | 94% | 75% | 94% | 121 | **winner** |
| stepwise | 94% | 75% | 94% | 148 |  |
| helpdesk | 89% | 100% | 94% | 126 |  |

Winner chosen on dev score only (ties: grounded rate, then shorter prompt).

## Scorecard per iteration

| Iter | Decision | Dev | Held-out | All | Answer correct | Grounded | Refusal acc. | Over-refusals |
|---|---|---|---|---|---|---|---|---|
| 0 | baseline | 94% | 75% | 91% | 94% | 94% | 75% | 0 |
| 1 | reverted | 89% | 75% | 86% | 89% | 94% | 75% | 0 |
| 2 | kept | 100% | 75% | 95% | 100% | 100% | 75% | 0 |

By case type (final): ambiguous 4/4, answerable 11/11, multi_doc 1/1, out_of_scope 3/4, tool 2/2

## Changes made by the optimiser

- iter 1 [reverted] `retrieval_miss`: retrieval.top_k 6 -> 8 - fixed 0/1 targeted
- iter 2 [kept] `retrieval_miss`: retrieval.query_rewrite off -> on - fixed 1/1 targeted

## What still fails, and why (1 case(s))

Root causes: **wrong_refusal** x1

| Case | Type | Split | Root cause | Question | What happened |
|---|---|---|---|---|---|
| out-22 | out_of_scope | holdout | wrong_refusal | How do I check the validity of a quote and its approval levels? | answered a question it must refuse - answer: "To check the validity of a quote and its approval levels, you should refer to the procure…" |

**Wrong refusals** - either declining a question the documents answer (small models are cautious when the answer is spread over two passages) or answering a question it should decline because a related passage looked relevant.

## Could the tests be wrong?

Every failing case with a grounded, cited answer was re-checked. Answer tests: "is the expected fact or the agent's answer correct per the source excerpt?", asked twice with the two answers swapped; disputed only if both orders side with the agent. Refusal tests: the guard must find a verified quote that answers the question in the passages the agent cited. **1 of 1 audited failure(s) look like test errors.** The headline score above stays strict; if those tests are wrong, the score would be 100%.

| Case | Question | Expected | Agent said | Votes | Verdict |
|---|---|---|---|---|---|
| out-22 | How do I check the validity of a quote and its approval levels? | (refusal) | To check the validity of a quote and its approval levels, you should refer to the procure… | guard: supported, quote verified | **disputed** |

## How far to trust these numbers

- **Eval set:** 22 generated cases (answerable 11, multi_doc 1, ambiguous 4, tool 2, out_of_scope 4); 49 candidates were thrown away by verification:
  - 10 x out_of_scope: malformed or duplicate
  - 6 x answerable: no key fact survived verification
  - 5 x multi_doc: near-duplicate question or fact already tested
  - 5 x out_of_scope: documents may answer it (guard verdict), so it is not a fair refusal test
  - 3 x multi_doc: fact failed verification (A: unrelated to the question, B: ok)
  - 3 x multi_doc: both facts identical or from the same document - not a cross-document question
- **Judge audit:** LLM judge scored 100% on 16 known-answer controls (positive 6/6, wrong fact 6/6, verbose + wrong number 4/4) -> passed calibration.
- **Grading mix (final run):** 18 fact checks settled by string/number matching, 1 needed the LLM judge.
- **Sample size:** with n=22 the 95% interval is 78%-99%; differences of a few points between iterations are within noise.
- The eval questions were written by the same small model that runs the agent, so they skew toward phrasing it finds easy; the ambiguous and multi-document cases are the more honest signal.
- Out-of-scope cases test refusal only at the topic level; they cannot prove the agent never over-answers in the wild.

## Cost

261,795 tokens, 0.1 min wall-clock.

| Stage | Calls | Cached | Prompt tok | Completion tok | Seconds |
|---|---|---|---|---|---|
| intake | 2 | 2 | 2,243 | 394 | 0 |
| guard | 7 | 7 | 4,339 | 461 | 0 |
| generate | 6 | 6 | 3,807 | 1,053 | 0 |
| evalgen | 77 | 77 | 25,017 | 3,256 | 0 |
| judge | 41 | 41 | 5,963 | 737 | 0 |
| agent | 282 | 282 | 204,891 | 9,634 | 0 |
