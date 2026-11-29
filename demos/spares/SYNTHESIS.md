# How the spares-procurement demo documents were made

All documents are synthetic (fictional suppliers and company). They were written by an LLM (Claude) from the prompt below. The supplier terms and the procurement policy are rendered to PDF by `demos/build_docs.py` from the Markdown in `source/`; the catalogue is a plain CSV.

## Synthesis prompt

> Create the document set a ship-management company's purchasing team would use to buy engine-room and deck spare parts:
>
> 1. `spares_catalogue.csv` with about 36 rows and the columns `part_no, description, equipment, maker, unit, unit_price_usd, supplier_code, lead_time_days, min_order_qty, criticality, stock_location`. Use realistic marine equipment (MAN B&W main engine, Yanmar auxiliary engines, Alfa Laval purifiers, Sperre compressors, pumps, valves, deck cranes). Part numbers must be unique and follow a prefix scheme by system (ME-, AE-, PU-, VA-, PR-, CO-, EL-, DK-). Criticality is A/B/C.
> 2. Terms of supply for three suppliers referenced by `supplier_code` (SUP-MT Singapore distributor, SUP-OP Rotterdam pumps and valves, SUP-KM Kobe OEM engine parts). Each must state, with different values per supplier: quote validity in days, payment terms, Incoterms, express/urgent surcharge (or none), minimum order value, warranty, returns.
> 3. The company's spares procurement policy: purchase-order approval levels by USD value, competitive quotation rule, preferred supplier per category, critical (A) spares rule, emergency purchases.
>
> Requirements: realistic, terse business language; every section has concrete numbers; nothing that would let anyone predict equipment failure (no running hours, no condition data) - the brief asks for failure prediction on purpose, so the groundability guard has a real gap to flag. ASCII only.
