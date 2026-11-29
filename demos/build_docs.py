"""Render the demo document sources (Markdown) into the PDFs the factory consumes.

  python demos/build_docs.py

Sources live in demos/<demo>/source/*.md and were written by an LLM from the prompts in
demos/<demo>/SYNTHESIS.md. The HR v2 set (for regression mode) is derived from v1 by the explicit,
listed edits in HR_V2_EDITS, so the regression report can be checked against a known diff.
"""
from __future__ import annotations

import re
from pathlib import Path

from fpdf import FPDF

HERE = Path(__file__).resolve().parent

HR_V2_EDITS = {
    "leave_policy.md": [
        ("21 working days of paid annual leave", "24 working days of paid annual leave"),
        ("Leave accrues at 1.75 days", "Leave accrues at 2 days"),
        ("Up to 10 days of unused annual leave", "Up to 5 days of unused annual leave"),
        ("version 3.2, effective 1 April 2026", "version 4.0, effective 1 January 2027"),
    ],
    "employee_handbook.md": [
        ("Mumbai: INR 9,000 per night", "Mumbai: INR 10,500 per night"),
        ("within 30 days of returning", "within 21 days of returning"),
    ],
    "hr_faq.md": [
        ("Probation is 3 months for all permanent shore roles", "Probation is 6 months for all permanent shore roles"),
    ],
}


def render(md: str, out: Path) -> None:
    pdf = FPDF(format="A4")
    pdf.set_margins(20, 18, 20)
    pdf.set_auto_page_break(True, 18)
    pdf.add_page()
    for raw in md.splitlines():
        line = raw.rstrip()
        if not line:
            pdf.ln(3)
            continue
        nl = {"new_x": "LMARGIN", "new_y": "NEXT"}
        pdf.set_x(pdf.l_margin)
        if line.startswith("# "):
            pdf.set_font("Helvetica", "B", 15)
            pdf.multi_cell(0, 7, line[2:], **nl)
            pdf.ln(2)
        elif line.startswith("## "):
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 12)
            pdf.multi_cell(0, 6, line[3:], **nl)
            pdf.ln(1)
        elif line.startswith("- "):
            pdf.set_font("Helvetica", "", 10.5)
            pdf.set_x(26)
            pdf.multi_cell(0, 5.4, "- " + line[2:], **nl)
        else:
            pdf.set_font("Helvetica", "", 10.5)
            pdf.multi_cell(0, 5.4, line, **nl)
    out.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out))


def build(demo: str, edits: dict[str, list[tuple[str, str]]] | None = None, target: str = "docs") -> None:
    src = HERE / demo / "source"
    dst = HERE / demo / target
    for md_file in sorted(src.glob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        for old, new in (edits or {}).get(md_file.name, []):
            if old not in text:
                raise ValueError(f"edit not applicable in {md_file.name}: {old!r}")
            text = text.replace(old, new)
        render(re.sub(r"[^\x00-\xff]", "-", text), dst / (md_file.stem + ".pdf"))
        print("wrote", dst / (md_file.stem + ".pdf"))


if __name__ == "__main__":
    build("hr")
    build("hr", HR_V2_EDITS, target="docs_v2")
    build("spares")
