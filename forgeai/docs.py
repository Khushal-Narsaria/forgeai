"""Load a folder of documents (PDF, TXT, MD, CSV, DOCX) into a uniform shape."""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED = {".pdf", ".txt", ".md", ".csv", ".docx"}


@dataclass
class Document:
    id: str
    name: str
    path: str
    kind: str  # pdf | text | csv
    text: str
    sha256: str
    columns: list[str] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)
    pages: int = 0

    @property
    def words(self) -> int:
        return len(self.text.split())

    def profile(self) -> dict:
        p = {"id": self.id, "name": self.name, "kind": self.kind, "words": self.words}
        if self.kind == "csv":
            p.update({"columns": self.columns, "rows": len(self.rows)})
        if self.pages:
            p["pages"] = self.pages
        return p


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", Path(name).stem.lower()).strip("_")


def _clean(text: str) -> str:
    text = text.replace("\r", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"-\n(?=[a-z])", "", text)  # de-hyphenate line breaks
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _read_pdf(path: Path) -> tuple[str, int]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = [p.extract_text() or "" for p in reader.pages]
    return _clean("\n\n".join(pages)), len(pages)


def _read_docx(path: Path) -> str:
    import zipfile

    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    return _clean(re.sub(r"<[^>]+>", "", xml))


def load_document(path: Path) -> Document:
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    ext = path.suffix.lower()
    doc_id = _slug(path.name)
    if ext == ".csv":
        text_in = raw.decode("utf-8-sig", "ignore")
        reader = csv.DictReader(io.StringIO(text_in))
        rows = [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in reader]
        cols = [c.strip() for c in (reader.fieldnames or [])]
        return Document(doc_id, path.name, str(path), "csv", text_in.strip(), sha, cols, rows)
    if ext == ".pdf":
        text, n = _read_pdf(path)
        return Document(doc_id, path.name, str(path), "pdf", text, sha, pages=n)
    if ext == ".docx":
        return Document(doc_id, path.name, str(path), "text", _read_docx(path), sha)
    return Document(doc_id, path.name, str(path), "text", _clean(raw.decode("utf-8", "ignore")), sha)


def load_folder(folder: str | Path) -> list[Document]:
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f"document folder not found: {folder}")
    docs = [load_document(p) for p in sorted(folder.rglob("*")) if p.is_file() and p.suffix.lower() in SUPPORTED]
    seen: dict[str, int] = {}
    for d in docs:  # make ids unique
        if d.id in seen:
            seen[d.id] += 1
            d.id = f"{d.id}_{seen[d.id]}"
        else:
            seen[d.id] = 0
    docs = [d for d in docs if d.text.strip()]
    if not docs:
        raise ValueError(f"no readable documents in {folder} (supported: {', '.join(sorted(SUPPORTED))})")
    return docs


def headings(doc: Document, limit: int = 25) -> list[str]:
    """Best-effort list of section headings - used to describe a document to the model cheaply."""
    if doc.kind == "csv":
        return doc.columns
    out = []
    for line in doc.text.splitlines():
        s = line.strip()
        if not s or len(s) > 80:
            continue
        if re.match(r"^(#+\s+|\d+(\.\d+)*\.?\s+[A-Z])", s) or (s.isupper() and len(s.split()) <= 8):
            out.append(s.lstrip("# ").strip())
        if len(out) >= limit:
            break
    return out
