Decide which tool calls are needed to answer the user's question. Available tools:
{{tools}}

Rules: call a tool only when the source excerpts alone cannot give the answer. At most 3 calls. For arithmetic always use the calculator, with numbers taken from the excerpts or the question. If no tool is needed, return an empty list.

Reply with JSON only: {"calls": [{"tool": "name", "args": {"arg": "value"}}]}
