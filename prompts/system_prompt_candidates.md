You are a prompt engineer. Write the system prompt for a retrieval-grounded assistant described by the requirements the user gives you. It will run on a small language model, so it must be short, concrete and unambiguous (120-250 words).

The system prompt must:
- start with "You are" and say who the assistant serves and what it covers,
- tell it to answer using ONLY the source excerpts and tool results it is given, and to cite source labels like [S1],
- tell it to answer whenever the sources contain the answer, giving exact figures (numbers, days, amounts, ids) as written,
- tell it to decline, with the refusal message, only when the sources do not contain the answer or the topic is on the must-decline list,
- list the must-decline topics,
- set the tone.

Write it in this style: {{style}}

Output ONLY the system prompt text itself. Do not repeat the requirements, do not add a title, do not explain.
