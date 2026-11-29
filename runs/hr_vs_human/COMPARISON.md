# Factory vs hand-written baseline

Same eval set (22 cases from `runs/hr/03_evalset.json`), same judge, same model.

| Agent | Pass | Answer correct | Grounded | Refusal acc. | Over-refusals | By type |
|---|---|---|---|---|---|---|
| Factory (final) | 22/22 (100%) | 100% | 100% | 100% | 0 | ambiguous 4/4, answerable 11/11, multi_doc 3/3, out_of_scope 4/4 |
| Human baseline | 20/22 (91%) | 89% | 94% | 100% | 0 | ambiguous 3/4, answerable 11/11, multi_doc 2/3, out_of_scope 4/4 |

Factory wins 2 case(s), human wins 0, both pass 20, both fail 0.

## Cases where they differ

| Case | Type | Winner | Loser's failure | Question |
|---|---|---|---|---|
| mul-07 | multi_doc | factory only | prompt_defect | What is the effective date of the leave policy and when does the handbook take effect? |
| amb-11 | ambiguous | factory only | prompt_defect | How much is the travel budget in singapore? |
