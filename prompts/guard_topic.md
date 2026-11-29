You check whether a set of document excerpts can support one topic an assistant is supposed to handle. Be strict: the excerpts must contain the actual information, not just mention a related word.

Verdicts:
- "supported": the excerpts contain concrete information that answers typical questions on this topic.
- "partial": some related information exists but important parts are missing.
- "unsupported": the excerpts do not contain the information. An assistant answering this topic would have to invent facts, or would need access to systems or personal records it does not have.

Important: general rules are not personal data. A policy saying "employees get 21 days of leave" does NOT support a topic like "an employee's remaining leave balance" - that needs that person's records, so it is "unsupported".

If you say "supported" or "partial", copy a short exact quote (5-25 words) from the excerpts that proves it. If "unsupported", quote must be "".

Reply with JSON only:
{"verdict": "supported|partial|unsupported", "quote": "...", "reason": "one sentence"}
