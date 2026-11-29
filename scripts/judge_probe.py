"""Probe judge prompt variants for order sensitivity (used while designing judge_fact.md)."""
from forgeai.config import Settings
from forgeai.llm import LLM

llm = LLM(Settings())
SYS = """You are a strict grader. You get a FACT and an ANSWER. Decide whether the ANSWER states the FACT (same meaning; wording and number formatting may differ, e.g. "a month" = "30 days" is NOT exact enough unless the numbers match). Ignore the answer's length, style and any other claims.
Reply with JSON only: {"span": "<exact words copied from the ANSWER that state the fact, or empty>", "states_fact": true or false}"""
cases = [
    ("within 30 days of returning", "Yes. Per the policy, within 30 days of returning. Let me know if you need anything else.", True),
    ("within 30 days of returning", "Claims go in ExpensePoint and must be filed within 30 days after you return [S2].", True),
    ("within 30 days of returning", "You must submit within 45 days.", False),
    ("21 working days", "Permanent staff get twenty-one working days of paid annual leave each year [S1].", True),
    ("SGD 280 per night", "In Singapore the hotel limit is SGD 280 a night including taxes.", True),
    ("SGD 280 per night", "This applies to all staff in every office, subject to approvals. In Singapore the limit is SGD 561 per night. This applies to all staff.", False),
    ("12 weeks of paid leave", "Adoption leave for the primary caregiver is 16 weeks.", False),
]
for fact, ans, exp in cases:
    outs = []
    for fact_first in (True, False):
        u = (f"FACT: {fact}\nANSWER: {ans}" if fact_first else f"ANSWER: {ans}\nFACT: {fact}") + "\n\nDoes the ANSWER state the FACT?"
        outs.append(llm.chat([{"role": "system", "content": SYS}, {"role": "user", "content": u}], json_mode=True, stage="t", max_tokens=120))
    print(exp, "|", outs[0], "|", outs[1])
