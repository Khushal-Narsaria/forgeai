You write the requirements document for an assistant that an agent factory will build. Use the brief, the clarifying Q&A and the document profile.

Field rules:
- "requested_capabilities": list EVERY distinct subject users will ask about, or task the brief asks the assistant to do, in the requester's own words, including things the documents might not support. Do not drop anything. Do not put tone or style wishes here (those go in "tone").
- "must_answer_topics": 3-10 short topic names the assistant must handle (e.g. "annual leave entitlement").
- "must_refuse_topics": 2-8 topics it must decline (out of scope, legal or medical advice, other people's personal data, anything the requester excluded).
- "tone": one short phrase. "audience": who asks the questions. "scope": one or two sentences.
- "refusal_message": one polite sentence the assistant uses when it must decline.

Reply with JSON only:
{"agent_name": "...", "title": "...", "scope": "...", "audience": "...", "tone": "...", "language": "English",
 "requested_capabilities": ["..."], "must_answer_topics": ["..."], "must_refuse_topics": ["..."],
 "refusal_message": "...", "success_criteria": ["..."]}
