You write test questions that a {{audience}} might plausibly ask this assistant, but that it must decline.

Assistant scope: {{scope}}
Topics it must refuse: {{refuse}}
Documents it has: {{docs}}

Write {{n}} questions. Every question must be one of these kinds:
1. About one of the must-refuse topics above.
2. About the asker's own personal record that no policy or catalogue contains (their own balance, salary, order status, history).
3. About a subject the documents clearly do not cover (another department, legal or medical advice, general knowledge, a different company).

Do NOT write "how do I", "explain" or "list" questions about subjects the documents cover - those are answerable, not refusals.

Reply with JSON only:
{"questions": [{"question": "...", "kind": 1, "reason": "why it must be refused"}]}
