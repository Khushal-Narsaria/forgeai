# How the HR demo documents were made

The three HR documents are synthetic (no real company). They were written by an LLM (Claude) from the prompt below, then rendered to PDF with `demos/build_docs.py`. The Markdown sources in `source/` are the exact text inside the PDFs.

## Synthesis prompt

> Write three internal HR documents for a fictional ship-management company, "Bluefin Ship Management", covering only its shore staff in the Mumbai and Singapore offices:
> 1. a **leave policy** (annual, sick, parental, bereavement, unpaid leave, public holidays),
> 2. an **employee handbook** (working hours, hybrid work, business travel and expenses, code of conduct, information security, performance reviews),
> 3. an **HR FAQ** in question-and-answer form (probation, notice period, pay dates, health insurance, referral bonus, leave applications, learning budget, resignation).
>
> Requirements:
> - Read like real internal documents: document number, version, effective date, numbered sections, plain language, no marketing tone.
> - Every section must contain concrete, checkable facts (days, amounts with currency, deadlines, approvers, named internal tools) so that test questions have unambiguous answers.
> - Where the two offices differ (maternity leave, currencies, insurance cover), state both values explicitly.
> - Some facts must only make sense when two documents are combined (for example PeopleDesk appears in the leave policy, the handbook and the FAQ).
> - Do NOT include any individual employee data (salaries, leave balances, names of employees). The FAQ should say explicitly that HR does not share individual salaries or balances. The demo brief deliberately asks for those, so the factory's groundability guard has something real to catch.
> - ASCII characters only (write INR / SGD / USD, not currency symbols).

## Regression variant (`docs_v2/`)

`docs_v2` is generated from the same sources with the explicit edits listed in `HR_V2_EDITS` in `demos/build_docs.py`: annual leave 21 → 24 days, accrual 1.75 → 2 days, carry-forward 10 → 5 days, Mumbai hotel cap INR 9,000 → 10,500, claim deadline 30 → 21 days, probation 3 → 6 months. Because the diff is known, the regression report can be checked by hand.
