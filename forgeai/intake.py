"""Stage 1: intake interviewer. Brief + documents -> at most 5 questions -> requirements document."""
from __future__ import annotations

from typing import Any

from .config import load_prompt
from .docs import Document, headings
from .interaction import Interaction
from .llm import LLM

MAX_QUESTIONS = 5


def fill(template: str, **kw: Any) -> str:
    for k, v in kw.items():
        template = template.replace("{{" + k + "}}", str(v))
    return template


def doc_profile_text(docs: list[Document]) -> str:
    lines = []
    for d in docs:
        p = d.profile()
        meta = f"{p['kind']}, {p['words']} words"
        if d.kind == "csv":
            meta = f"csv table, {p['rows']} rows, columns: {', '.join(d.columns)}"
            sample = "; ".join(f"{k}={v}" for k, v in (d.rows[0].items() if d.rows else []))
            lines.append(f"- {d.name} ({meta})\n  first row: {sample[:300]}")
        else:
            hs = headings(d, 14)
            opening = " ".join(d.text.split()[:45])
            lines.append(f"- {d.name} ({meta})\n  sections: {' | '.join(hs) or 'n/a'}\n  opening: {opening}")
    return "\n".join(lines)


def _str_list(v: Any, cap: int) -> list[str]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        return []
    out, seen = [], set()
    for x in v:
        s = str(x).strip() if not isinstance(x, dict) else str(next(iter(x.values()), "")).strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out[:cap]


def _validate_questions(obj: Any) -> list[dict[str, str]]:
    qs = obj.get("questions") if isinstance(obj, dict) else obj
    if not isinstance(qs, list):
        raise ValueError('expected {"questions": [...]}')
    out = []
    for q in qs:
        if isinstance(q, str):
            q = {"question": q}
        if isinstance(q, dict) and str(q.get("question", "")).strip():
            out.append({"question": str(q["question"]).strip(), "why": str(q.get("why", "")).strip(),
                        "default_assumption": str(q.get("default_assumption", "")).strip() or "Use the documents as the only source."})
    return out[:MAX_QUESTIONS]  # hard cap, whatever the model returned


def _validate_requirements(obj: Any) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object")
    req = {
        "agent_name": str(obj.get("agent_name") or obj.get("title") or "Assistant").strip()[:60],
        "title": str(obj.get("title") or obj.get("agent_name") or "Assistant").strip()[:100],
        "scope": str(obj.get("scope", "")).strip(),
        "audience": str(obj.get("audience", "")).strip() or "staff",
        "tone": str(obj.get("tone", "")).strip() or "clear and professional",
        "language": str(obj.get("language", "English")).strip() or "English",
        "requested_capabilities": _str_list(obj.get("requested_capabilities"), 12),
        "must_answer_topics": _str_list(obj.get("must_answer_topics"), 10),
        "must_refuse_topics": _str_list(obj.get("must_refuse_topics"), 8),
        "refusal_message": str(obj.get("refusal_message", "")).strip(),
        "success_criteria": _str_list(obj.get("success_criteria"), 6),
    }
    if not req["scope"] or not req["must_answer_topics"]:
        raise ValueError("scope and must_answer_topics must be non-empty")
    if not req["refusal_message"]:
        req["refusal_message"] = "Sorry, I can't help with that from the documents I have. Please contact the responsible team."
    return req


def run_intake(llm: LLM, brief: str, docs: list[Document], interaction: Interaction, log=print) -> dict[str, Any]:
    profile = doc_profile_text(docs)
    log("intake: drafting clarifying questions")
    questions = llm.json(
        load_prompt("intake_questions"),
        f"BRIEF:\n{brief}\n\nDOCUMENTS:\n{profile}",
        stage="intake", validate=_validate_questions,
    )
    log(f"intake: {len(questions)} question(s) for the requester ({interaction.mode} mode)")
    answers = interaction.ask(questions)
    qa = "\n".join(f"Q: {a['question']}\nA ({a['source']}): {a['answer']}" for a in answers) or "(no questions asked)"
    log("intake: writing requirements")
    req = llm.json(
        load_prompt("intake_requirements"),
        f"BRIEF:\n{brief}\n\nCLARIFYING Q&A:\n{qa}\n\nDOCUMENTS:\n{profile}",
        stage="intake", validate=_validate_requirements, max_tokens=1200,
    )
    req["brief"] = brief
    req["clarifications"] = answers
    req["assumptions"] = [a["answer"] for a in answers if a["source"] == "assumption" and a["answer"]]
    req["documents"] = [d.profile() for d in docs]
    return req


def requirements_markdown(req: dict[str, Any]) -> str:
    def bullets(xs):
        return "\n".join(f"- {x}" for x in xs) or "- (none)"

    g = req.get("groundability", {})
    rows = "\n".join(
        f"| {t['topic']} | **{t['verdict']}** | {t.get('evidence_doc') or '-'} | {t.get('reason','')} |" for t in g.get("topics", [])
    )
    flags = "\n".join(f"- ⚠ {f}" for f in g.get("flags", [])) or "- none"
    qa = "\n".join(f"- **Q:** {c['question']}\n  **A** _({c['source']})_: {c['answer']}" for c in req.get("clarifications", []))
    return f"""# Requirements - {req['title']}

**Brief.** {req.get('brief','')}

| | |
|---|---|
| Agent name | {req['agent_name']} |
| Audience | {req['audience']} |
| Tone | {req['tone']} |
| Language | {req['language']} |
| Checkpoint | {req.get('checkpoint','-')} |

## Scope
{req['scope']}

## Must answer
{bullets(req['must_answer_topics'])}

## Must refuse
{bullets(req['must_refuse_topics'])}

Refusal message: "{req['refusal_message']}"

## Requested capabilities (as phrased in the brief)
{bullets(req['requested_capabilities'])}

## Clarifying questions
{qa or '- none asked'}

## Groundability check
| Topic | Verdict | Evidence | Reason |
|---|---|---|---|
{rows}

### Flags
{flags}
"""
