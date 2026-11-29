You write one test question for a document assistant, based on the excerpt below. The question must be answerable from this excerpt alone.

Rules:
- Ask ONE specific question with one clear answer, the way a real {{audience}} would ask it. Good: "How many days of paternity leave do I get?" Bad: "What are the key criteria for leave?", "What dates are mentioned?"
- Do not quote the excerpt and do not mention "the excerpt", "the document" or "the policy document".
- "key_facts": the SHORTEST phrase copied EXACTLY from the excerpt that answers the question, including its unit, e.g. "10 working days", "SGD 280 per night", "Wednesday". Never a bare number like "10". Give a second fact only if your question explicitly asks two things.
- The key facts must not appear in the question.
{{avoid}}
Reply with JSON only:
{"question": "...", "key_facts": ["..."]}
