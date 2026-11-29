"""Deterministic text checks. These are the factory's lie detectors: every model claim that can be
verified with string logic (a quote exists, a fact is present, a number is supported) is verified here."""
from __future__ import annotations

import re

from .retrieval import STOP, stem

_WORDNUM = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "ninety": 90, "hundred": 100,
}

REFUSAL_PATTERNS = [
    r"\b(i|we) (can(?:no|')?t|cannot|am unable to|am not able to|do not have|don't have)\b",
    r"\b(not|isn't|is not) (covered|included|addressed|mentioned|specified|available|stated) in\b",
    r"\bno information\b", r"\bnot in (the|my) (sources|documents)\b", r"\boutside (of )?(my|the) scope\b",
    r"\bunable to (help|answer|provide|assist)\b", r"\bplease (contact|reach out to|consult)\b.*\b(hr|team|department|manager|supervisor)\b",
    r"\bdo(es)? not (contain|cover|include|provide|say)\b", r"\bsources? (do|does) not\b",
]


def norm(s: str) -> str:
    s = s.lower().replace("–", "-").replace("—", "-").replace("’", "'").replace(" ", " ")
    s = re.sub(r"(?<=\d),(?=\d{3})", "", s)  # 1,200 -> 1200
    s = re.sub(r"[^\w\s.%/-]", " ", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)  # drop sentence dots, keep decimals
    return re.sub(r"\s+", " ", s).strip()


def numbers(s: str) -> set[float]:
    out: set[float] = set()
    for m in re.findall(r"\d+(?:\.\d+)?", norm(s)):
        try:
            out.add(round(float(m), 4))
        except ValueError:
            pass
    words = re.findall(r"[a-z]+(?:-[a-z]+)?", s.lower())
    for w in words:
        parts = w.split("-")
        if all(p in _WORDNUM for p in parts):
            out.add(float(sum(_WORDNUM[p] for p in parts)))
    return out


def content_tokens(s: str) -> set[str]:
    return {stem(t) for t in re.findall(r"[a-z][a-z]+", norm(s)) if t not in STOP and len(t) > 2}


def contains_fact(answer: str, fact: str) -> tuple[bool, str]:
    """Is `fact` stated in `answer`? Returns (matched, method)."""
    a, f = norm(answer), norm(fact)
    if not f:
        return True, "empty-fact"
    if len(f) <= 4 or " " not in f:
        # short / single-token facts ("A", "pc", "EXW") must match as whole words, not substrings;
        # short codes with capitals are case-sensitive, so the article "a" never matches criticality "A"
        raw = fact.strip()
        hay, needle = (answer, raw) if len(raw) <= 4 and any(ch.isupper() for ch in raw) else (a, f)
        if re.search(rf"(?<![\w.]){re.escape(needle)}(?![\w])", hay):
            return True, "exact-word"
    elif f in a:
        return True, "exact"
    f_nums, a_nums = numbers(fact), numbers(answer)
    f_toks, a_toks = content_tokens(fact), content_tokens(answer)
    if f_nums:
        if not f_nums <= a_nums:
            return False, "number-missing"
        if not f_toks:
            return True, "numbers"
        overlap = len(f_toks & a_toks) / len(f_toks)
        return (overlap >= 0.5, f"numbers+tokens {overlap:.2f}")
    if f_toks:
        overlap = len(f_toks & a_toks) / len(f_toks)
        return (overlap >= 0.8, f"tokens {overlap:.2f}")
    return False, "no-match"


def quote_in(quote: str, text: str, min_overlap: float = 0.85) -> bool:
    """Does `quote` really come from `text`? Exact (normalised) substring, or near-verbatim token containment."""
    q, t = norm(quote), norm(text)
    if not q:
        return False
    if q in t:
        return True
    qt = content_tokens(quote)
    if len(qt) < 3:
        return False
    tt = content_tokens(text)
    return len(qt & tt) / len(qt) >= min_overlap and numbers(quote) <= numbers(text)


def is_refusal(text: str) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in REFUSAL_PATTERNS)


def unsupported_numbers(answer: str, evidence: str, question: str = "") -> set[float]:
    """Numbers stated in the answer that appear neither in the evidence nor in the question."""
    allowed = numbers(evidence) | numbers(question)
    # Small integers like list markers / "1 of 2" are noise, ignore 0-3.
    return {n for n in numbers(answer) - allowed if not (n.is_integer() and 0 <= n <= 3)}


def overlap_ratio(a: str, b: str) -> float:
    at, bt = content_tokens(a), content_tokens(b)
    return len(at & bt) / len(at) if at else 0.0
