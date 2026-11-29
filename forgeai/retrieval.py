"""Chunking + BM25 retrieval. Pure Python on purpose: deterministic, no model download, easy to inspect."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from .docs import Document

STOP = set(
    """a an and are as at be been but by can could do does for from has have how i if in into is it its may
    me might must my no not of on or our shall should so than that the their them then there these they this
    to us was we were what when where which who whom why will with would you your yours about any also each
    per such via than up out""".split()
)

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")


def stem(w: str) -> str:
    for suf in ("ations", "ation", "ity", "ings", "ing", "ies", "ied", "ed", "es", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            if suf in ("ies", "ied"):
                return w[: -len(suf)] + "y"
            return w[: -len(suf)]
    return w


def tokenize(text: str, keep_stop: bool = False) -> list[str]:
    toks = TOKEN_RE.findall(text.lower())
    return [stem(t) for t in toks if keep_stop or t not in STOP]


@dataclass
class Chunk:
    id: str
    doc_id: str
    doc_name: str
    heading: str
    text: str
    kind: str = "text"  # text | rows
    title: str = ""  # document title line, indexed with every chunk

    def render(self, label: str) -> str:
        head = f" > {self.heading}" if self.heading else ""
        return f"[{label}] ({self.doc_name}{head})\n{self.text}"


def _split_sections(text: str) -> list[tuple[str, str]]:
    """Split on heading-looking lines; keep the heading as context for every chunk under it."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in text.splitlines():
        s = line.strip()
        is_heading = bool(s) and len(s) <= 80 and (
            re.match(r"^(#+\s+|\d+(\.\d+)*\.?\s+[A-Z][^.]{0,70}$)", s) or (s.isupper() and 1 <= len(s.split()) <= 8)
        )
        if is_heading:
            sections.append((s.lstrip("# ").strip(), []))
        else:
            sections[-1][1].append(line)
    return [(h, "\n".join(b).strip()) for h, b in sections if "\n".join(b).strip()]


def chunk_document(doc: Document, chunk_words: int = 180, overlap: int = 30, rows_per_chunk: int = 1) -> list[Chunk]:
    chunks: list[Chunk] = []
    if doc.kind == "csv":
        for i in range(0, len(doc.rows), rows_per_chunk):
            group = doc.rows[i : i + rows_per_chunk]
            body = "\n".join("; ".join(f"{k}: {v}" for k, v in r.items()) for r in group)
            chunks.append(Chunk(f"{doc.id}#{len(chunks)}", doc.id, doc.name, f"rows {i+1}-{i+len(group)}", body, "rows"))
        return chunks
    for heading, body in _split_sections(doc.text):
        paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        buf: list[str] = []
        for para in paras:
            words = para.split()
            if len(buf) + len(words) > chunk_words and buf:
                chunks.append(Chunk(f"{doc.id}#{len(chunks)}", doc.id, doc.name, heading, " ".join(buf)))
                buf = buf[-overlap:] if overlap else []
            # very long paragraph: hard-split
            while len(words) > chunk_words:
                take = chunk_words - len(buf)
                buf.extend(words[:take])
                words = words[take:]
                chunks.append(Chunk(f"{doc.id}#{len(chunks)}", doc.id, doc.name, heading, " ".join(buf)))
                buf = buf[-overlap:] if overlap else []
            buf.extend(words)
        if buf:
            chunks.append(Chunk(f"{doc.id}#{len(chunks)}", doc.id, doc.name, heading, " ".join(buf)))
    title = next((ln.strip().lstrip("# ") for ln in doc.text.splitlines() if ln.strip()), "")[:120]
    for c in chunks:
        c.title = title
    return chunks


class BM25Index:
    def __init__(self, chunks: list[Chunk], k1: float = 1.4, b: float = 0.7, title_boost: int = 2):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.docs_tokens = []
        for c in chunks:
            # heading + document name are repeated so they count more than body text
            meta = f"{c.heading} {re.sub(r'[_.-]', ' ', c.doc_name)} " * title_boost + c.title + " "
            self.docs_tokens.append(tokenize(meta + c.text))
        self.tf = [Counter(t) for t in self.docs_tokens]
        self.lens = [len(t) for t in self.docs_tokens]
        self.avgdl = (sum(self.lens) / len(self.lens)) if self.lens else 1.0
        df: Counter = Counter()
        for t in self.tf:
            df.update(t.keys())
        n = len(chunks)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}

    def score(self, query: str) -> list[float]:
        q = tokenize(query)
        out = []
        for tf, dl in zip(self.tf, self.lens):
            s = 0.0
            for w in q:
                f = tf.get(w)
                if not f:
                    continue
                s += self.idf.get(w, 0.0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            out.append(s)
        return out

    def search(self, query: str, top_k: int = 5, extra_queries: list[str] | None = None) -> list[tuple[Chunk, float]]:
        scores = self.score(query)
        for eq in extra_queries or []:  # multi-query fusion: take the max per chunk
            for i, s in enumerate(self.score(eq)):
                scores[i] = max(scores[i], s * 0.9)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        return [(self.chunks[i], scores[i]) for i in ranked[:top_k] if scores[i] > 0]

    def max_score(self, query: str) -> float:
        s = self.score(query)
        return max(s) if s else 0.0
