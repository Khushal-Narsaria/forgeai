# Iteration log

## Iteration 0 - baseline
dev 17/18 (94%) · holdout 3/4 (75%) · all 20/22 (91%)

Dev failures going in: retrieval_miss x1

## Iteration 1 - reverted
dev 16/18 (89%) · holdout 3/4 (75%) · all 19/22 (86%)

Dev failures going in: retrieval_miss x1
- **retrieval.top_k 6 -> 8**  
  category: `retrieval_miss` · why: relevant chunks ranked just below the cut-off  
  targeted cases: amb-15 · fixed: none
- regressions caused: mul-12

Dev score before 94% -> after 89% => **reverted**

## Iteration 2 - kept
dev 18/18 (100%) · holdout 3/4 (75%) · all 21/22 (95%)

Dev failures going in: retrieval_miss x1
- **retrieval.query_rewrite off -> on**  
  category: `retrieval_miss` · why: users' wording differs from document vocabulary; add LLM query rewriting (multi-query BM25)  
  targeted cases: amb-15 · fixed: amb-15

Dev score before 94% -> after 100% => **kept**
