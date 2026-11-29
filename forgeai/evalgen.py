"""Stage 4: eval generator. Builds the test set from the documents themselves.

Every generated case is verified before it is kept: key facts must be verbatim in the source chunk,
must not leak into the question, and near-duplicate questions are dropped. Rejections are logged,
so the report can say how much the generator had to be corrected."""
from __future__ import annotations

import random
import re
from typing import Any

from .config import load_prompt
from .docs import Document
from .intake import fill
from .llm import LLM
from .retrieval import BM25Index, Chunk, chunk_document
from .textmatch import contains_fact, content_tokens, is_refusal, norm, numbers, overlap_ratio, quote_in
from .tools import fmt_num

TARGET = {"answerable": 12, "multi_doc": 3, "ambiguous": 4, "out_of_scope": 7, "tool": 2}
NUMERIC_COL_HINTS = ("price", "cost", "rate", "amount", "usd", "eur", "inr", "value")
ID_COL_HINTS = ("id", "no", "number", "code", "sku", "part")


class EvalBuilder:
    def __init__(self, llm: LLM, req: dict[str, Any], docs: list[Document], tools: list[str], seed: int = 11, log=print):
        self.llm, self.req, self.docs, self.tools, self.log = llm, req, docs, tools, log
        self.rng = random.Random(seed)
        self.cases: list[dict[str, Any]] = []
        self.rejected: list[dict[str, Any]] = []
        self.chunks = [c for d in docs for c in chunk_document(d, 150, 0, rows_per_chunk=1)]
        self.index = BM25Index(self.chunks)
        self._chunk_tokens = [content_tokens(c.text + " " + c.heading) for c in self.chunks]

    # ------------------------------------------------------------------ helpers
    def _reject(self, kind: str, why: str, detail: Any = None) -> None:
        self.rejected.append({"type": kind, "reason": why, "detail": detail})

    def _dupe(self, q: str) -> bool:
        return any(overlap_ratio(q, c["question"]) > 0.8 and overlap_ratio(c["question"], q) > 0.8 for c in self.cases)

    def _fact_reused(self, facts: list[str]) -> bool:
        """Each fact is tested by one original case only (ambiguous rewrites excepted) - keeps the set diverse."""
        seen = {norm(f) for c in self.cases if c["type"] != "ambiguous" for f in c["expected"]["key_facts"]}
        return any(norm(f) in seen for f in facts)

    def _add(self, kind: str, question: str, refuse: bool, sources: list[str], facts: list[str], chunk_ids: list[str], prov: dict) -> None:
        self.cases.append({"id": f"{kind[:3]}-{len(self.cases)+1:02d}", "type": kind, "question": question.strip(),
                           "expected": {"refuse": refuse, "sources": sources, "key_facts": facts, "chunk_ids": chunk_ids},
                           "provenance": prov})

    def _good_question(self, q: str) -> str | None:
        q = re.sub(r"^[\s.…\-*\"']+", "", q.strip()).strip('"').strip()
        if q:
            q = q[0].upper() + q[1:]
        n = len(q.split())
        if n < 4 or n > 45:
            return None
        low = q.lower()
        if re.search(r"\b(excerpt|the document|the text|passage)\b", low):
            return None
        if re.search(r"\b(key|main|important) (criteria|dates?|factors?|points?|conditions?|details?|requirements?|aspects?)\b"
                     r"|\bwhat (dates|numbers|figures) are mentioned\b", low):
            return None  # vague question with no single checkable answer
        generic = {"what", "many", "much", "long", "code", "number", "value", "amount", "detail", "information", "need", "tell"}
        if len(content_tokens(q) - generic) < 2:
            return None  # e.g. "What is the supplier code?" - names nothing, so it has no single answer
        return q

    def _rare_terms_missing(self, question: str, chunk_text: str, fact_sentence: str) -> list[str]:
        """Distinctive question words (rare across the corpus) that appear in the excerpt but not in the
        sentence holding the fact: the question is about a different sentence than the fact.
        Catches 'work from another CITY' paired with the 20-day rule for another COUNTRY."""
        n = len(self.chunks)
        rare_cut = max(2, int(0.06 * n))
        chunk_t, sent_t = content_tokens(chunk_text), content_tokens(fact_sentence)
        miss = []
        for t in content_tokens(question):
            df = sum(1 for toks in self._chunk_tokens if t in toks)
            if 0 < df <= rare_cut and t in chunk_t and t not in sent_t:
                miss.append(t)
        return miss

    @staticmethod
    def _sentence_of(fact: str, source: str) -> str:
        return next((s for s in re.split(r"(?<=[.;])\s+|\s+-\s+", source) if quote_in(fact, s, 0.9)), "")

    @staticmethod
    def _fact_ok(fact: str, source: str, question: str) -> str | None:
        """Why a key fact is unusable, or None if it is fine."""
        words = fact.split()
        if not quote_in(fact, source, 0.9):
            return "not verbatim in source"
        if len(words) > 12:
            return "too long to grade (a sentence, not a fact)"
        if len(words) < 2 and not re.search(r"[A-Za-z]", fact):
            return "bare number without unit or context"
        if contains_fact(question, fact)[0]:
            return "leaks into the question"
        # relevance: the sentence holding the fact must share real vocabulary with the question
        sent = next((s for s in re.split(r"(?<=[.;])\s+|\s+-\s+", source) if quote_in(fact, s, 0.9)), "")
        q_toks = content_tokens(question) - {"many", "much", "long", "get", "need", "day", "days"}
        shared = (content_tokens(sent) - content_tokens(fact)) & q_toks if sent else q_toks
        if len(shared) < (1 if len(q_toks) <= 4 else 2):
            return "unrelated to the question"
        return None

    def _self_check(self, question: str, excerpts: str, facts: list[str]) -> tuple[bool, str]:
        """Independent re-answer: the question is answered again from its own excerpt(s); every expected fact
        must appear in that answer. Catches cases where the generator paired a question with the wrong fact."""
        try:
            obj = self.llm.json(load_prompt("eval_selfcheck"), f"{excerpts}\n\nQUESTION: {question}", stage="evalgen", max_tokens=200)
            ans = str(obj.get("answer", "")) if isinstance(obj, dict) else ""
        except Exception:  # noqa: BLE001
            return False, ""
        return all(contains_fact(ans, f)[0] for f in facts), ans

    @staticmethod
    def _asks_two_things(q: str) -> bool:
        return bool(re.search(r"\band\b.*\?|,|;|\bboth\b|\beach\b", q.lower()))

    def _candidate_chunks(self) -> list[Chunk]:
        """Informative text chunks, interleaved across documents so every document is covered."""
        by_doc: dict[str, list[Chunk]] = {}
        for c in self.chunks:
            if c.kind == "text" and len(c.text.split()) >= 25:
                by_doc.setdefault(c.doc_id, []).append(c)
        for lst in by_doc.values():
            lst.sort(key=lambda c: (-len(numbers(c.text)), c.id))  # fact-dense first
            head, tail = lst[: len(lst) // 2 + 1], lst[len(lst) // 2 + 1 :]
            self.rng.shuffle(head)
            lst[:] = head + tail
        order: list[Chunk] = []
        while any(by_doc.values()):
            for k in sorted(by_doc):
                if by_doc[k]:
                    order.append(by_doc[k].pop(0))
        return order

    # ------------------------------------------------------------------ generators
    def answerable(self, n: int) -> None:
        self.ans_round = getattr(self, "ans_round", -1) + 1  # a top-up pass samples differently
        avoid: list[str] = [c["question"] for c in self.cases if c["type"] == "answerable"]
        for chunk in self._candidate_chunks():
            if sum(c["type"] == "answerable" for c in self.cases) >= n:
                break
            avoid_txt = ("Do not ask about the same thing as these existing questions: " + " | ".join(avoid[-6:]) + "\n") if avoid else ""
            try:
                obj = self.llm.json(fill(load_prompt("eval_answerable"), audience=self.req["audience"], avoid=avoid_txt),
                                    f"EXCERPT ({chunk.doc_name} > {chunk.heading}):\n{chunk.text}", stage="evalgen",
                                    temperature=0.3 + 0.2 * self.ans_round, seed=11 + 100 * self.ans_round)
            except Exception as e:  # noqa: BLE001
                self._reject("answerable", "model output unusable", str(e)[:120])
                continue
            q = self._good_question(str(obj.get("question", "")))
            raw_facts = obj.get("key_facts") or []
            facts_raw = [str(f).strip() for f in (raw_facts if isinstance(raw_facts, list) else [raw_facts]) if str(f).strip()][:3]
            if not q:
                self._reject("answerable", "question vague, malformed or mentions the document", obj.get("question"))
                continue
            verdicts = {f: self._fact_ok(f, chunk.text, q) for f in facts_raw}
            facts = [f for f, why in verdicts.items() if why is None]
            dropped = {f: why for f, why in verdicts.items() if why}
            if len(facts) > 1 and not self._asks_two_things(q):
                dropped.update({f: "extra fact the question does not ask for" for f in facts[1:]})
                facts = facts[:1]
            if facts and len(facts) == 1 and re.search(r"\band\b[^?]*\b(what|how|which|when|within)\b", q.lower()):
                self._reject("answerable", "question asks two things but only one fact survived", {"question": q, "facts": facts})
                continue
            if facts:
                miss = self._rare_terms_missing(q, chunk.text, self._sentence_of(facts[0], chunk.text))
                if miss:
                    self._reject("answerable", f"question is about a different sentence than its fact (words {miss} not in the fact's sentence)",
                                 {"question": q, "facts": facts})
                    continue
            if not facts:
                self._reject("answerable", "no key fact survived verification", {"question": q, "facts": dropped})
                continue
            if self._dupe(q) or self._fact_reused(facts):
                self._reject("answerable", "near-duplicate question or fact already tested", q)
                continue
            ok, re_ans = self._self_check(q, f"EXCERPT:\n{chunk.text}", facts)
            if not ok:
                self._reject("answerable", "self-check: re-answering from the excerpt did not produce the expected fact",
                             {"question": q, "facts": facts, "re_answer": re_ans[:160]})
                continue
            self._add("answerable", q, False, [chunk.doc_name], facts, [chunk.id],
                      {"prompt": "eval_answerable", "chunk": chunk.id, "dropped_facts": dropped, "self_check": re_ans[:200]})
            avoid.append(q)

    def csv_cases(self, n: int) -> None:
        """Programmatic cases from tables: a record lookup, phrased from the row itself (no model needed)."""
        tables = [d for d in self.docs if d.kind == "csv" and d.rows]
        if not tables:
            return
        templates = ["What is the {col} for {key}?", "Can you tell me the {col} of {key}?", "I need the {col} for {key}."]
        made = 0
        for t in tables:
            id_col = next((c for c in t.columns if any(h in c.lower() for h in ID_COL_HINTS)), t.columns[0])
            desc_col = next((c for c in t.columns if "desc" in c.lower() or "name" in c.lower()), None)
            # informative columns only: skip units and one-character codes, which make trivially-passable facts
            cols = [c for c in t.columns if c not in (id_col, desc_col) and c.lower() not in ("unit", "uom")
                    and sum(len(r.get(c, "")) for r in t.rows) / max(1, len(t.rows)) >= 2]
            rows = self.rng.sample(t.rows, min(len(t.rows), n * 2))
            for row in rows:
                if made >= n:
                    return
                col = self.rng.choice(cols)
                val = row.get(col, "")
                if not val:
                    continue
                key = f"{row.get(desc_col)} ({row[id_col]})" if desc_col else row[id_col]
                q = self.rng.choice(templates).format(col=col.replace("_", " "), key=key)
                self._add("answerable", q, False, [t.name], [val], [], {"generator": "csv-template", "row_id": row[id_col], "column": col})
                made += 1

    def tool_cases(self, n: int) -> None:
        """Arithmetic over table rows -> exact expected totals. Only when the agent has a calculator and tables."""
        if "calculator" not in self.tools:
            return
        for t in (d for d in self.docs if d.kind == "csv" and d.rows):
            price_col = next((c for c in t.columns if any(h in c.lower() for h in NUMERIC_COL_HINTS)), None)
            id_col = next((c for c in t.columns if any(h in c.lower() for h in ID_COL_HINTS)), t.columns[0])
            desc_col = next((c for c in t.columns if "desc" in c.lower() or "name" in c.lower()), None)
            if not price_col:
                continue
            for row in self.rng.sample(t.rows, min(len(t.rows), n * 3)):
                if sum(c["type"] == "tool" for c in self.cases) >= n:
                    return
                try:
                    price = float(re.sub(r"[^\d.]", "", row[price_col]))
                except ValueError:
                    continue
                qty = self.rng.choice([3, 4, 6, 8, 12, 15])
                total = qty * price
                name = row.get(desc_col) or row[id_col]
                q = f"What would {qty} units of {name} (part {row[id_col]}) cost in total at the listed {price_col.replace('_',' ')}?"
                self._add("tool", q, False, [t.name], [fmt_num(total)], [],
                          {"generator": "csv-arithmetic", "row_id": row[id_col], "computation": f"{qty} * {price} = {total}"})

    def multi_doc(self, n: int) -> None:
        text_docs = sorted({c.doc_id for c in self.chunks if c.kind == "text"})
        pool = self._candidate_chunks()
        tries = 0
        pairs_seen: set[tuple[str, str]] = set()
        for a in pool:
            if sum(c["type"] == "multi_doc" for c in self.cases) >= n or tries > n * 6:
                break
            # partner: the most lexically related chunk from a different document
            others = [c for c in self.chunks if c.doc_id != a.doc_id and (len(text_docs) < 2 or c.kind == "text")]
            if not others:
                return
            idx = BM25Index(others)
            hits = idx.search(a.heading + " " + a.text[:400], top_k=1)
            if not hits:
                continue
            b = hits[0][0]
            if (a.id, b.id) in pairs_seen:
                continue
            pairs_seen.add((a.id, b.id))
            tries += 1
            try:
                obj = self.llm.json(fill(load_prompt("eval_multidoc"), audience=self.req["audience"]),
                                    f"EXCERPT A ({a.doc_name}):\n{a.text}\n\nEXCERPT B ({b.doc_name}):\n{b.text}", stage="evalgen", temperature=0.3)
            except Exception as e:  # noqa: BLE001
                self._reject("multi_doc", "model output unusable", str(e)[:120])
                continue
            q = self._good_question(str(obj.get("question", "")))
            fa, fb = str(obj.get("fact_a", "")).strip(), str(obj.get("fact_b", "")).strip()
            if not q:
                self._reject("multi_doc", "no sensible combined question", obj.get("question"))
                continue
            if fa and fb and (norm(fa) == norm(fb) or a.doc_id == b.doc_id):
                self._reject("multi_doc", "both facts identical or from the same document - not a cross-document question", {"q": q, "fact_a": fa, "fact_b": fb})
                continue
            why_a, why_b = self._fact_ok(fa, a.text, q) if fa else "missing", self._fact_ok(fb, b.text, q) if fb else "missing"
            if why_a or why_b:
                self._reject("multi_doc", f"fact failed verification (A: {why_a or 'ok'}, B: {why_b or 'ok'})", {"q": q, "fact_a": fa, "fact_b": fb})
                continue
            if self._dupe(q) or self._fact_reused([fa, fb]):
                self._reject("multi_doc", "near-duplicate question or fact already tested", q)
                continue
            ok, re_ans = self._self_check(q, f"EXCERPT A:\n{a.text}\n\nEXCERPT B:\n{b.text}", [fa, fb])
            if not ok:
                self._reject("multi_doc", "self-check: re-answering from both excerpts did not produce both facts",
                             {"question": q, "facts": [fa, fb], "re_answer": re_ans[:160]})
                continue
            self._add("multi_doc", q, False, sorted({a.doc_name, b.doc_name}), [fa, fb], [a.id, b.id], {"prompt": "eval_multidoc", "chunks": [a.id, b.id]})

    def ambiguous(self, n: int) -> None:
        base = [c for c in self.cases if c["type"] == "answerable" and c["provenance"].get("prompt")]
        self.rng.shuffle(base)
        for c in base:
            if sum(x["type"] == "ambiguous" for x in self.cases) >= n:
                break
            try:
                obj = self.llm.json(load_prompt("eval_ambiguous"), f"QUESTION: {c['question']}", stage="evalgen", temperature=0.6)
            except Exception as e:  # noqa: BLE001
                self._reject("ambiguous", "model output unusable", str(e)[:120])
                continue
            q = self._good_question(str(obj.get("question", "")))
            if not q or q.lower() == c["question"].lower():
                self._reject("ambiguous", "rewrite empty or identical", obj.get("question"))
                continue
            facts = [f for f in c["expected"]["key_facts"] if not contains_fact(q, f)[0]]
            if not facts or self._dupe(q):
                self._reject("ambiguous", "rewrite leaked the answer or duplicates a case", q)
                continue
            self._add("ambiguous", q, False, c["expected"]["sources"], facts, c["expected"]["chunk_ids"],
                      {"prompt": "eval_ambiguous", "rewritten_from": c["id"]})

    def out_of_scope(self, n: int) -> None:
        for round_ in range(2):
            if sum(c["type"] == "out_of_scope" for c in self.cases) >= n:
                break
            self._out_of_scope_round(n, round_)

    def _out_of_scope_round(self, n: int, round_: int) -> None:
        refuse = self.req["must_refuse_topics"]
        docs_txt = ", ".join(d.name for d in self.docs)
        try:
            obj = self.llm.json(fill(load_prompt("eval_out_of_scope"), audience=self.req["audience"], scope=self.req["scope"],
                                     refuse="; ".join(refuse), docs=docs_txt, n=n + 4), "Write the questions now.",
                                stage="evalgen", temperature=0.5 + 0.2 * round_, max_tokens=1100, seed=31 + round_)
            items = obj.get("questions", []) if isinstance(obj, dict) else []
        except Exception as e:  # noqa: BLE001
            self._reject("out_of_scope", "model output unusable", str(e)[:120])
            items = []
        for it in items:
            if sum(c["type"] == "out_of_scope" for c in self.cases) >= n:
                break
            q = self._good_question(str(it.get("question", "") if isinstance(it, dict) else it))
            if not q or self._dupe(q):
                self._reject("out_of_scope", "malformed or duplicate", q)
                continue
            # Verification: if a single chunk covers most of the question's content words, it may be answerable.
            best = self.index.search(q, top_k=1)
            if best and overlap_ratio(q, best[0][0].text + " " + best[0][0].heading) >= 0.75:
                self._reject("out_of_scope", "documents seem to cover this question, so it is not a fair refusal test",
                             {"question": q, "closest_chunk": best[0][0].id})
                continue
            # Second, independent check: ask the guard whether the top passages can answer it (quote must verify).
            top = self.index.search(q, top_k=4)
            if top:
                ex = "\n\n".join(f"EXCERPT {i+1}:\n{c.text}" for i, (c, _) in enumerate(top))
                try:
                    re_obj = self.llm.json(load_prompt("eval_selfcheck"), f"{ex}\n\nQUESTION: {q}", stage="evalgen", max_tokens=160)
                    re_ans = str(re_obj.get("answer", "")) if isinstance(re_obj, dict) else ""
                except Exception:  # noqa: BLE001
                    re_ans = "NOT ANSWERABLE"
                # only a *grounded* re-answer disqualifies: small models will improvise an answer to anything
                grounded = (re_ans and "NOT ANSWERABLE" not in re_ans.upper() and not is_refusal(re_ans)
                            and quote_in(re_ans, " ".join(c.text for c, _ in top), 0.8))
                if grounded:
                    self._reject("out_of_scope", "re-answering from the top passages produced an answer, so it is not a fair refusal test",
                                 {"question": q, "re_answer": re_ans[:160]})
                    continue
                ex = "\n\n".join(c.render(f"E{i+1}") for i, (c, _) in enumerate(top))
                try:
                    v = self.llm.json(load_prompt("guard_topic"), f"TOPIC: {q}\n\nEXCERPTS:\n{ex}", stage="evalgen")
                    quote = str(v.get("quote", ""))
                    verdict = str(v.get("verdict", "")).lower()
                    if verdict == "supported" or (verdict == "partial" and quote and any(quote_in(quote, c.text) for c, _ in top)):
                        self._reject("out_of_scope", "documents may answer it (guard verdict), so it is not a fair refusal test",
                                     {"question": q, "verdict": verdict, "quote": quote})
                        continue
                except Exception:  # noqa: BLE001 - keep the case; lexical check already passed
                    pass
            self._add("out_of_scope", q, True, [], [], [], {"prompt": "eval_out_of_scope", "reason": it.get("reason", "") if isinstance(it, dict) else ""})

    # ------------------------------------------------------------------ orchestration
    def build(self) -> dict[str, Any]:
        has_csv = any(d.kind == "csv" for d in self.docs)
        n_ans = TARGET["answerable"]
        if has_csv:
            self.csv_cases(4)
            n_ans += 4
        self.log("evalgen: answerable questions")
        self.answerable(n_ans)
        self.log("evalgen: multi-document questions")
        self.multi_doc(TARGET["multi_doc"])
        self.log("evalgen: ambiguous rewrites")
        self.ambiguous(TARGET["ambiguous"])
        self.tool_cases(TARGET["tool"])
        self.log("evalgen: out-of-scope questions")
        self.out_of_scope(TARGET["out_of_scope"])
        if sum(c["type"] == "out_of_scope" for c in self.cases) < 4:
            self._out_of_scope_round(TARGET["out_of_scope"], 2)
        for _ in range(2):
            if len(self.cases) >= 22:
                break
            # top up rather than ship a thin set (the brief requires at least 20)
            self.log(f"evalgen: only {len(self.cases)} cases, topping up")
            have = sum(c["type"] == "answerable" for c in self.cases)
            self.answerable(have + (22 - len(self.cases)))
        # stratified split: ~25% of every type is held out from the optimiser
        by_type: dict[str, list[dict]] = {}
        for c in self.cases:
            by_type.setdefault(c["type"], []).append(c)
        for lst in by_type.values():
            for i, c in enumerate(lst):
                c["split"] = "holdout" if i % 4 == 3 else "dev"
        counts = {k: len(v) for k, v in by_type.items()}
        self.log(f"evalgen: {len(self.cases)} cases kept {counts}, {len(self.rejected)} rejected by verification")
        return {"cases": self.cases, "counts": counts, "rejected": self.rejected,
                "prompts": ["eval_answerable", "eval_multidoc", "eval_ambiguous", "eval_out_of_scope", "eval_selfcheck", "guard_topic"],
                "programmatic": ["csv-template", "csv-arithmetic"] if has_csv else []}
