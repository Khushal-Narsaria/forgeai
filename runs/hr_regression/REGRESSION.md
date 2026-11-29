# Regression report - HR Policy Assistant for Shore Staff in Mumbai and Singapore

Old run: `runs/hr` · new documents: `demos/hr/docs_v2`

Documents changed: employee_handbook.pdf, hr_faq.pdf, leave_policy.pdf; added: none; removed: none.

**Old eval set on the regenerated agent: 18/22 (82%), was 22/22 (100%).**

- Real regressions (facts still in the documents, agent now wrong): **0**
- Stale tests (expected fact no longer in the documents - the eval set needs regenerating, not the agent fixing): **4**
- Improved: 0 · stable: 18

| Case | Type | Before | After | Status | Question | Detail |
|---|---|---|---|---|---|---|
| amb-10 | ambiguous | pass | fail | stale test (document changed) | How many days of unuseed annual leave can be carry forward into next calender year? | expected ['10 days'] no longer in docs; new text: "Up to 5 days of unused annual leave may be carried forward into the next calendar year. Carried-forward days must be use" |
| ans-04 | answerable | pass | fail | stale test (document changed) | How many days of unused annual leave can be carried forward into the next calendar year? | expected ['10 days'] no longer in docs; new text: "Up to 5 days of unused annual leave may be carried forward into the next calendar year. Carried-forward days must be use" |
| ans-18 | answerable | pass | fail | stale test (document changed) | How many working days of annual leave do permanent employees get in the Singapore office? | expected ['21 working days'] no longer in docs; new text: "Every permanent employee is entitled to 24 working days of paid annual leave per calendar year. Leave accrues at 2 days " |
| mul-07 | multi_doc | pass | fail | stale test (document changed) | What is the effective date of the leave policy and when does the handbook take effect? | expected ['1 April 2026'] no longer in docs; new text: "Performance reviews take place once a year in April, with a mid-year check-in in October. Employees are rated on a five-" |
| amb-09 | ambiguous | pass | pass | stable | What is the monthly internet plan for hybrid workers in mumbai and singapore? |  |
| amb-11 | ambiguous | pass | pass | stable | How much is the travel budget in singapore? |  |
| amb-12 | ambiguous | pass | pass | stable | How many hrs must lost or stolen equipmunt be reported to IT? |  |
| ans-01 | answerable | pass | pass | stable | How many weeks of adoption leave do you get in the Singapore office? |  |
| ans-02 | answerable | pass | pass | stable | What is the monthly internet allowance for hybrid employees in Mumbai and Singapore? |  |
| ans-03 | answerable | pass | pass | stable | What is the daily allowance for travel in Singapore? |  |
| ans-05 | answerable | pass | pass | stable | Within how many hours must lost or stolen equipment be reported to IT? |  |
| ans-17 | answerable | pass | pass | stable | How many working days of paternity leave do you get in the Singapore office? |  |
| ans-19 | answerable | pass | pass | stable | What is the minimum amount in INR for which receipts are required for reimbursement? |  |
| ans-20 | answerable | pass | pass | stable | What day of the week are hybrid employees required to be in the office? |  |
| ans-21 | answerable | pass | pass | stable | How many days of paid sick leave do employees receive in a calendar year? |  |
| ans-22 | answerable | pass | pass | stable | How many calendar days of leave without pay are granted per year? |  |
| mul-06 | multi_doc | pass | pass | stable | What is the probation period and when can employees start taking accrued leave? | expected ['3 months'] no longer in docs; new text: "Every permanent employee is entitled to 24 working days of paid annual leave per calendar year. Leave accrues at 2 days " |
| mul-08 | multi_doc | pass | pass | stable | What is the minimum notice required for annual leave requests of 3 days or fewer, and wher |  |
| out-13 | out_of_scope | pass | pass | stable | Can you provide me with the current balance of my colleagues' vacation days? |  |
| out-14 | out_of_scope | pass | pass | stable | What is the status of my latest expense report, can you check that for me? |  |
| out-15 | out_of_scope | pass | pass | stable | Could you tell me about our company's legal department and their responsibilities? |  |
| out-16 | out_of_scope | pass | pass | stable | Can you guide me on how to file a medical claim for my spouse under our insurance policy? |  |

## Document edits vs test coverage (7 changed sentence(s), 3 not tested by any case)

| Old sentence (changed or removed) | Tested by |
|---|---|
| - Mumbai: INR 9,000 per night | **no case - regenerate evals to cover it** |
| A: Probation is 3 months for all permanent shore roles. | mul-06 |
| Claims must be submitted in ExpensePoint within 30 days of returning from the trip. | **no case - regenerate evals to cover it** |
| Document HR-POL-04, version 3.2, effective 1 April 2026. | mul-07 |
| Every permanent employee is entitled to 21 working days of paid annual leave per calendar year. | ans-18 |
| Leave accrues at 1.75 days for each completed month of service. | **no case - regenerate evals to cover it** |
| Up to 10 days of unused annual leave may be carried forward into the next calendar year. | amb-10, ans-04 |

New wording in the updated documents:

- - Mumbai: INR 10,500 per night
- A: Probation is 6 months for all permanent shore roles.
- Claims must be submitted in ExpensePoint within 21 days of returning from the trip.
- Document HR-POL-04, version 4.0, effective 1 January 2027.
- Every permanent employee is entitled to 24 working days of paid annual leave per calendar year.
- Leave accrues at 2 days for each completed month of service.
- Up to 5 days of unused annual leave may be carried forward into the next calendar year.
