"""Stage 3: agent generator. Requirements + documents -> a complete declarative agent definition."""
from __future__ import annotations

import datetime as dt
import statistics
from typing import Any

from . import __version__
from .config import Settings, load_prompt
from .docs import Document
from .intake import fill
from .llm import LLM
from .retrieval import _split_sections
from .textmatch import content_tokens, norm, quote_in
from .tools import REGISTRY

PROMPT_STYLES = {
    "strict": "strict and minimal - a short role line followed by numbered imperative rules",
    "stepwise": "procedural - tell the assistant to first read the sources, then answer, then cite, then check it did not add anything",
    "helpdesk": "a warm helpdesk persona in plain prose, which still never answers beyond the sources",
}


# ------------------------------------------------------------------ retrieval parameters
def choose_retrieval(docs: list[Document]) -> dict[str, Any]:
    """Deterministic, explainable choice of chunking/retrieval from document statistics."""
    text_docs = [d for d in docs if d.kind != "csv"]
    section_lens = [len(b.split()) for d in text_docs for _, b in _split_sections(d.text)] or [150]
    median_sec = statistics.median(section_lens)
    chunk_words = int(min(260, max(110, median_sec * 1.1)))
    overlap = max(20, chunk_words // 6)
    total_words = sum(d.words for d in docs)
    top_k = 4 if len(docs) <= 2 else 5
    if any(d.kind == "csv" for d in docs):
        top_k += 1
    why = (f"median section length {int(median_sec)} words -> chunks of ~{chunk_words} words with {overlap} overlap, "
           f"so most sections stay whole; {len(docs)} document(s), {total_words} words -> top_k={top_k}.")
    if any(d.kind == "csv" for d in docs):
        why += " CSV rows are indexed one row per chunk so a single record can be retrieved and cited."
    return {
        "chunking": {"strategy": "section-aware", "chunk_words": chunk_words, "overlap_words": overlap, "csv_rows_per_chunk": 1},
        "retrieval": {"method": "bm25", "top_k": top_k, "title_boost": 2, "query_rewrite": False, "min_score": 0.0},
        "rationale": why,
    }


# ------------------------------------------------------------------ tools
def _validate_tools(obj: Any) -> list[dict[str, Any]]:
    ts = obj.get("tools") if isinstance(obj, dict) else obj
    if not isinstance(ts, list):
        raise ValueError('expected {"tools": [...]}')
    out = []
    for t in ts:
        if isinstance(t, dict) and t.get("name") in REGISTRY:
            out.append({"name": t["name"], "attach": bool(t.get("attach")), "evidence": str(t.get("evidence", "")), "reason": str(t.get("reason", ""))})
    if not out:
        raise ValueError("no known tool names in reply")
    return out


def select_tools(llm: LLM, req: dict[str, Any], docs: list[Document], log=print) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Two independent signals must agree: the model's judgement (with a verified quote) and lexical
    evidence in what the requester asked for. Must-refuse topics are excluded from the evidence text."""
    ask_text = " ".join([req.get("brief", ""), req["scope"], *req["must_answer_topics"], *req.get("requested_capabilities", [])])
    # Remove capabilities the guard rejected, so a rejected ask cannot pull in a tool.
    rejected = {t["topic"] for t in req.get("groundability", {}).get("topics", []) if t["verdict"] == "unsupported"}
    ask_text_ok = " ".join([req.get("brief", ""), req["scope"], *req["must_answer_topics"],
                            *[c for c in req.get("requested_capabilities", []) if c not in rejected]])
    has_csv = any(d.kind == "csv" for d in docs)
    registry_txt = "\n".join(f"- {s.name}: {s.description} NEEDED WHEN: {s.needed_when}. NOT NEEDED WHEN: {s.not_needed_when}."
                             for s in REGISTRY.values())
    doc_kinds = ", ".join(f"{d.name} ({d.kind})" for d in docs)
    llm_votes = {t["name"]: t for t in llm.json(
        load_prompt("tool_select"),
        f"REGISTRY:\n{registry_txt}\n\nBRIEF:\n{req.get('brief','')}\n\nSCOPE: {req['scope']}\nMUST ANSWER: {', '.join(req['must_answer_topics'])}\n"
        f"DOCUMENTS: {doc_kinds}",
        stage="generate", validate=_validate_tools)}

    decisions, attached = [], []
    low = norm(ask_text_ok)
    for name, spec in REGISTRY.items():
        vote = llm_votes.get(name, {"attach": False, "evidence": "", "reason": "model gave no vote"})
        hits = sorted({t for t in spec.evidence_terms if t in low})
        quote_ok = bool(vote["evidence"]) and quote_in(vote["evidence"], ask_text, 0.8)
        if spec.requires_csv and not has_csv:
            attach, rule = False, "no CSV documents, so a CSV lookup has nothing to read"
        elif name == "weather" and not hits:
            attach, rule = False, "nothing in the brief mentions weather or sea/port conditions"
        elif vote["attach"] and (quote_ok or hits):
            attach, rule = True, "model asked for it and the brief supports it"
        elif len(hits) >= 2 or (spec.requires_csv and has_csv and hits):
            attach, rule = True, "strong lexical evidence in the brief (model vote overridden)"
        elif vote["attach"]:
            attach, rule = False, "model asked for it but could not point to evidence in the brief (vote rejected)"
        else:
            attach, rule = False, "not needed"
        decisions.append({"tool": name, "attach": attach, "rule": rule, "model_vote": vote["attach"],
                          "model_evidence": vote["evidence"], "evidence_verified": quote_ok, "brief_terms": hits, "model_reason": vote["reason"]})
        if attach:
            attached.append({"name": name, "reason": f"{rule}. {vote['reason']}".strip(), "evidence": hits or [vote["evidence"]]})
        log(f"generate: tool {name}: {'ATTACH' if attach else 'skip'} - {rule}")
    return attached, decisions


# ------------------------------------------------------------------ system prompt
ECHO_MARKERS = ("requirements:", "must answer:", "must refuse:", "notes from the groundability", "refusal message:", "audience:")


def prompt_problems(p: str) -> list[str]:
    """Deterministic checks on a generated system prompt. Small models often echo their input instead."""
    probs = []
    n = len(p.split())
    if n < 50 or n > 420:
        probs.append(f"length {n} words (want 50-420)")
    low = p.lower()
    if "you " not in low[:200] and not low.startswith("you"):
        probs.append("does not address the assistant as 'you'")
    echoed = [m for m in ECHO_MARKERS if m in low]
    if echoed:
        probs.append(f"echoes the requirements block ({', '.join(echoed)})")
    return probs


def template_prompt(req: dict[str, Any]) -> str:
    """Deterministic fallback prompt, used when no generated candidate passes the checks."""
    return (f"You are {req['agent_name']}, an assistant for {req['audience']}. {req['scope']}\n\n"
            "Rules:\n"
            "1. Answer only from the source excerpts [S#] and tool results [T#] you are given, and cite the labels you used.\n"
            "2. If the sources contain the answer, give it directly with the exact figures as written (numbers, days, amounts, ids).\n"
            f"3. If the sources do not contain the answer, or the question is about a topic you must decline, reply: \"{req['refusal_message']}\"\n"
            f"4. Topics you must decline: {'; '.join(req['must_refuse_topics'])}.\n"
            f"5. Tone: {req['tone']}. Keep answers to a few sentences.")


def _repair_prompt(prompt: str, req: dict[str, Any]) -> tuple[str, list[str]]:
    """Deterministic post-checks: the generated prompt must carry the non-negotiables."""
    fixes = []
    low = prompt.lower()
    missing_refuse = [t for t in req["must_refuse_topics"] if len(content_tokens(t) & content_tokens(prompt)) < max(1, len(content_tokens(t)) // 2)]
    if missing_refuse:
        prompt += "\n\nAlways decline these topics: " + "; ".join(missing_refuse) + "."
        fixes.append(f"added {len(missing_refuse)} must-refuse topic(s) the draft left out")
    if req["refusal_message"].lower()[:40] not in low:
        prompt += f'\nWhen you decline, say: "{req["refusal_message"]}"'
        fixes.append("added the exact refusal message")
    if "cite" not in low and "[s" not in low:
        prompt += "\nCite the source labels (e.g. [S1]) that support each statement."
        fixes.append("added citation rule")
    return prompt, fixes


def generate_prompts(llm: LLM, req: dict[str, Any], styles: list[str], log=print) -> list[dict[str, Any]]:
    req_txt = (f"Agent: {req['agent_name']}\nAudience: {req['audience']}\nScope: {req['scope']}\nTone: {req['tone']}\n"
               f"Must answer: {'; '.join(req['must_answer_topics'])}\nMust refuse: {'; '.join(req['must_refuse_topics'])}\n"
               f"Refusal message: {req['refusal_message']}\nNotes from the groundability check: {' '.join(req.get('groundability',{}).get('flags', [])) or 'none'}")
    out = []
    sys_txt = load_prompt("system_prompt_candidates")
    for style in styles:
        p, rejected = "", []
        for attempt in range(3):  # plain text, not JSON: small models mangle long strings inside JSON
            raw = llm.chat([{"role": "system", "content": fill(sys_txt, style=PROMPT_STYLES[style])},
                            {"role": "user", "content": f"Requirements for the assistant:\n{req_txt}\n\nWrite the system prompt now."}],
                           stage="generate", temperature=0.4 + 0.2 * attempt, max_tokens=700, seed=17 + attempt)
            cand = raw.strip().strip("`").strip()
            cand = cand.split("\n", 1)[1].strip() if cand.lower().startswith(("system prompt", "**system prompt")) else cand
            probs = prompt_problems(cand)
            if not probs:
                p = cand
                break
            rejected.append({"attempt": attempt + 1, "problems": probs, "text": cand[:400]})
            log(f"generate: '{style}' draft {attempt+1} rejected: {'; '.join(probs)}")
        source = "generated"
        if not p:
            p, source = template_prompt(req), "deterministic template (all drafts failed checks)"
        p, fixes = _repair_prompt(p, req)
        out.append({"style": style, "system_prompt": p, "source": source, "auto_repairs": fixes, "rejected_drafts": rejected})
        log(f"generate: prompt candidate '{style}' ({len(p.split())} words, {source}, {len(fixes)} repair(s))")
    return out


# ------------------------------------------------------------------ definition
def build_definition(settings: Settings, req: dict[str, Any], docs: list[Document], system_prompt: str,
                     tools: list[dict[str, Any]], retrieval: dict[str, Any], domain: str) -> dict[str, Any]:
    return {
        "forgeai_version": __version__,
        "kind": "forgeai.agent/v1",
        "name": req["agent_name"],
        "title": req["title"],
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "domain": domain,
        "scope": {"summary": req["scope"], "audience": req["audience"], "must_answer": req["must_answer_topics"],
                  "must_refuse": req["must_refuse_topics"], "refusal_message": req["refusal_message"]},
        "system_prompt": system_prompt,
        "prompt_patches": [],
        "knowledge": {"folder": "knowledge", "documents": [{"id": d.id, "file": d.name, "kind": d.kind, "sha256": d.sha256} for d in docs],
                      **{k: retrieval[k] for k in ("chunking", "retrieval")}, "rationale": retrieval["rationale"]},
        "tools": tools,
        "output_contract": {
            "format": "json",
            "schema": {"answer": "string", "citations": "list of source labels like S1 or T1", "refused": "boolean"},
            "rules": ["cite at least one source label unless refused", "use the refusal message when refusing",
                      "never state a number that is not in a cited source or tool result"],
            "max_answer_words": 160,
            "enforce_number_check": False,
        },
        "generation": {"model": settings.model, "temperature": 0.1, "max_tokens": 450},
    }
