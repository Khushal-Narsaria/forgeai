"""The generic agent runtime. Loads ANY ForgeAI agent definition and answers questions with it.
This is what the factory evaluates, and what the chat runner (CLI and web) uses."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import load_prompt
from .docs import Document, load_folder
from .intake import fill
from .llm import LLM
from .retrieval import BM25Index, Chunk, chunk_document
from .textmatch import is_refusal, unsupported_numbers
from .tools import REGISTRY, ToolBox


class Agent:
    def __init__(self, definition: dict[str, Any], docs: list[Document], llm: LLM):
        if definition.get("kind") != "forgeai.agent/v1":
            raise ValueError("not a ForgeAI agent definition (kind must be forgeai.agent/v1)")
        self.d = definition
        self.docs = docs
        self.llm = llm
        self.rebuild()

    @classmethod
    def load(cls, path: str | Path, llm: LLM) -> "Agent":
        path = Path(path)
        d = json.loads(path.read_text(encoding="utf-8"))
        folder = path.parent / d["knowledge"].get("folder", "knowledge")
        return cls(d, load_folder(folder), llm)

    def rebuild(self) -> None:
        ch = self.d["knowledge"]["chunking"]
        self.chunks: list[Chunk] = [c for doc in self.docs for c in chunk_document(doc, ch["chunk_words"], ch["overlap_words"], ch.get("csv_rows_per_chunk", 1))]
        self.index = BM25Index(self.chunks, title_boost=self.d["knowledge"]["retrieval"].get("title_boost", 2))
        self.toolbox = ToolBox([t["name"] for t in self.d.get("tools", [])], self.docs)

    # -------------------------------------------------------------- prompt assembly
    def system_text(self) -> str:
        parts = [self.d["system_prompt"].strip()]
        patches = [p for p in self.d.get("prompt_patches", []) if p.get("active", True)]
        if patches:
            parts.append("Additional rules:\n" + "\n".join(f"- {p['rule']}" for p in patches))
        if self.d.get("generation", {}).get("extractive"):
            parts.append("Answer style: first copy the exact sentence(s) from the sources that answer the question, "
                         "then add at most one short sentence of explanation. Never round or reword figures.")
        parts.append(load_prompt("agent_answer").replace("the refusal message", f'the refusal message ("{self.d["scope"]["refusal_message"]}")'))
        return "\n\n".join(parts)

    # -------------------------------------------------------------- pipeline
    def retrieve(self, question: str) -> list[tuple[Chunk, float]]:
        r = self.d["knowledge"]["retrieval"]
        extra: list[str] = []
        if r.get("query_rewrite"):
            try:
                obj = self.llm.json(fill(load_prompt("agent_query_rewrite"), domain=self.d.get("domain", "company")), question,
                                    stage="agent", max_tokens=120)
                extra = [str(q) for q in obj.get("queries", [])][:2] if isinstance(obj, dict) else []
            except Exception:  # noqa: BLE001 - rewrite is an optimisation, never fatal
                extra = []
        return self.index.search(question, r.get("top_k", 4), extra)

    def plan_tools(self, question: str, sources: str, prior: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not self.toolbox.names:
            return []
        tool_txt = "\n".join(f"- {s['name']}({', '.join(s['args'])}): {s['description']}" for s in self.toolbox.specs())
        prior_txt = "\n".join(f"{c['tool']}({json.dumps(c['args'])}) -> {c['result'][:400]}" for c in prior) or "none"
        try:
            obj = self.llm.json(fill(load_prompt("agent_tool_plan"), tools=tool_txt),
                                f"SOURCES:\n{sources[:3500]}\n\nTOOL RESULTS SO FAR:\n{prior_txt}\n\nQUESTION: {question}",
                                stage="agent", max_tokens=250)
        except Exception:  # noqa: BLE001
            return []
        calls = obj.get("calls", []) if isinstance(obj, dict) else []
        done = {(c["tool"], json.dumps(c["args"], sort_keys=True)) for c in prior}
        out = []
        for c in calls[:3]:
            if isinstance(c, dict) and c.get("tool") in self.toolbox.names:
                args = c.get("args") if isinstance(c.get("args"), dict) else {}
                if (c["tool"], json.dumps(args, sort_keys=True)) not in done:
                    out.append({"tool": c["tool"], "args": args})
        return out

    def answer(self, question: str, history: list[dict[str, str]] | None = None) -> dict[str, Any]:
        q_for_search = question
        if history and len(question.split()) < 7:  # short follow-up: carry the previous user turn into retrieval
            prev = next((h["content"] for h in reversed(history) if h["role"] == "user"), "")
            q_for_search = f"{prev} {question}"
        hits = self.retrieve(q_for_search)
        sources = [{"label": f"S{i+1}", "doc": c.doc_name, "chunk_id": c.id, "heading": c.heading, "text": c.text, "score": round(s, 2)}
                   for i, (c, s) in enumerate(hits)]
        src_txt = "\n\n".join(c.render(f"S{i+1}") for i, (c, _) in enumerate(hits)) or "(no matching excerpts)"

        tool_calls: list[dict[str, Any]] = []
        for _round in range(2):  # a lookup can feed a calculation in the second round
            planned = self.plan_tools(question, src_txt, tool_calls)
            if not planned:
                break
            for c in planned:
                c["result"] = self.toolbox.run(c["tool"], c["args"])
                c["label"] = f"T{len(tool_calls)+1}"
                tool_calls.append(c)
            if "calculator" not in self.toolbox.names or any(c["tool"] == "calculator" for c in tool_calls):
                break
        tool_txt = "\n\n".join(f"[{c['label']}] {c['tool']}({json.dumps(c['args'])}):\n{c['result']}" for c in tool_calls)

        r = self.d["knowledge"]["retrieval"]
        note = ""
        if r.get("min_score", 0) and (not hits or hits[0][1] < r["min_score"]):
            note = "\nNOTE: retrieval found no strong match for this question. If the sources do not clearly answer it, refuse.\n"
        convo = ""
        if history:
            convo = "CONVERSATION SO FAR:\n" + "\n".join(f"{h['role']}: {h['content'][:300]}" for h in history[-4:]) + "\n\n"
        user = f"{convo}SOURCES:\n{src_txt}\n\n" + (f"TOOL RESULTS:\n{tool_txt}\n\n" if tool_txt else "") + f"{note}QUESTION: {question}"

        gen = self.d.get("generation", {})
        raw_obj: Any = None
        try:
            raw_obj = self.llm.json(self.system_text(), user, stage="agent", temperature=gen.get("temperature", 0.1),
                                    max_tokens=gen.get("max_tokens", 450), retries=1)
        except Exception as e:  # noqa: BLE001 - contract violation, recorded below
            raw_obj = {"answer": "", "_error": str(e)}
        out = self._enforce(question, raw_obj, sources, tool_calls)

        thr = gen.get("refusal_recheck")
        if thr and out["refused"] and hits and hits[0][1] >= thr and not out["contract"]["blocked_by_number_check"]:
            recheck = user + ("\n\nNOTE: the excerpts above scored as strong matches for this question. Read [S1] and [S2] "
                              "again carefully. If any excerpt answers the question, answer it with citations. Refuse only if none does.")
            try:
                obj2 = self.llm.json(self.system_text(), recheck, stage="agent", temperature=0.0,
                                     max_tokens=gen.get("max_tokens", 450), retries=1, seed=99)
                second = self._enforce(question, obj2, sources, tool_calls)
                if not second["refused"]:
                    second["contract"]["rechecked_refusal"] = True
                    return second
            except Exception:  # noqa: BLE001
                pass
        return out

    # -------------------------------------------------------------- output contract
    def _enforce(self, question: str, obj: Any, sources: list[dict], tool_calls: list[dict]) -> dict[str, Any]:
        violations: list[str] = []
        if not isinstance(obj, dict):
            obj, violations = {"answer": str(obj)}, ["reply was not a JSON object"]
        answer = str(obj.get("answer", "")).strip()
        if obj.get("_error"):
            violations.append("model never produced valid JSON")
        labels = {s["label"] for s in sources} | {c["label"] for c in tool_calls}
        raw_cites = obj.get("citations", [])
        cites = [str(c).strip("[] ") for c in (raw_cites if isinstance(raw_cites, list) else [raw_cites])]
        bad = [c for c in cites if c not in labels]
        cites = [c for c in dict.fromkeys(cites) if c in labels]
        if bad:
            violations.append(f"cited unknown source label(s): {', '.join(bad)}")
        refused = bool(obj.get("refused")) or (not cites and is_refusal(answer))
        if not answer:
            violations.append("empty answer")
            answer, refused = self.d["scope"]["refusal_message"], True
        if not refused and not cites:
            violations.append("answer has no citations")
        # Hallucination check uses everything the model was shown; citing the wrong label is a separate (grounding) issue.
        evidence = " ".join(f"{s['heading']} {s['text']}" for s in sources) + " " + " ".join(c["result"] for c in tool_calls)
        bad_nums = sorted(unsupported_numbers(answer, evidence, question)) if not refused else []
        if bad_nums:
            violations.append(f"numbers not found in any source: {', '.join(map(str, bad_nums))}")
        contract = self.d.get("output_contract", {})
        if len(answer.split()) > contract.get("max_answer_words", 10_000):
            violations.append("answer longer than the contract allows")
        blocked = False
        if bad_nums and contract.get("enforce_number_check"):
            blocked = True
            answer = self.d["scope"]["refusal_message"] + " (I could not verify every figure against the documents.)"
            refused, cites = True, []
        return {"answer": answer, "citations": cites, "refused": refused, "sources": sources, "tool_calls": tool_calls,
                "contract": {"valid": not violations, "violations": violations, "blocked_by_number_check": blocked}}


def describe(definition: dict[str, Any]) -> str:
    tools = ", ".join(t["name"] for t in definition.get("tools", [])) or "none"
    r = definition["knowledge"]["retrieval"]
    return (f"{definition['title']} | tools: {tools} | retrieval: {r['method']} top_k={r['top_k']}"
            f"{' +rewrite' if r.get('query_rewrite') else ''} | patches: {len(definition.get('prompt_patches', []))}")


_ = REGISTRY  # re-exported for callers that introspect the runtime
