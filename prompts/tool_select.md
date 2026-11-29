You choose which tools an assistant needs. Attach a tool ONLY if typical user questions in this brief cannot be answered without it. Attaching an unnecessary tool is a defect (for example, an HR policy assistant with a weather tool).

For each tool in the registry decide attach true or false. If true, "evidence" must be an exact phrase copied from the brief or requirements that shows the need. If false, "evidence" is "".

Reply with JSON only:
{"tools": [{"name": "...", "attach": true, "evidence": "...", "reason": "one sentence"}]}
