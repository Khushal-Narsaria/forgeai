"""Tests for the deterministic parts of the factory (no model needed): python -m pytest -q"""
from pathlib import Path

import pytest

from forgeai.docs import load_folder
from forgeai.generator import choose_retrieval, prompt_problems, template_prompt
from forgeai.guard import ACTION_HINTS, _dedupe_topics, is_style
from forgeai.intake import _validate_questions, _validate_requirements
from forgeai.judge import scorecard, wilson
from forgeai.llm import extract_json
from forgeai.optimizer import Optimizer, classify
from forgeai.retrieval import BM25Index, chunk_document
from forgeai.textmatch import contains_fact, is_refusal, numbers, quote_in, unsupported_numbers
from forgeai.tools import ToolBox, safe_eval

ROOT = Path(__file__).resolve().parent.parent


def test_extract_json_handles_prose_and_fences():
    assert extract_json('Sure! ```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('noise {"q": "x {y}", "n": [1,2]} trailing') == {"q": "x {y}", "n": [1, 2]}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_numbers_and_fact_matching():
    assert numbers("INR 3,00,000 and SGD 5,000") >= {5000.0}
    assert 21.0 in numbers("twenty-one days")
    assert contains_fact("You get 21 working days of paid leave [S1].", "21 working days")[0]
    assert contains_fact("Staff get twenty-one working days a year", "21 working days")[0]
    assert not contains_fact("You get 24 working days.", "21 working days")[0]
    assert contains_fact("The limit is SGD 280 a night.", "SGD 280 per night")[0]
    # one-letter / short facts must match whole words, not any substring
    assert not contains_fact("It is a critical part for the main engine.", "A")[0]
    assert contains_fact("Its criticality is A.", "A")[0]
    assert contains_fact("Delivery is EXW Kobe.", "EXW")[0]


def test_quote_verification_rejects_invented_quotes():
    src = "Claims must be submitted in ExpensePoint within 30 days of returning from the trip."
    assert quote_in("submitted in ExpensePoint within 30 days", src)
    assert not quote_in("submitted within 45 days of the trip", src)


def test_refusal_and_unsupported_numbers():
    assert is_refusal("I'm sorry, I can't answer that from the documents.")
    assert not is_refusal("You get 10 working days of paternity leave.")
    assert unsupported_numbers("It is 45 days.", "within 30 days") == {45.0}
    assert unsupported_numbers("It is 30 days.", "within 30 days") == set()


def test_calculator_is_safe_and_exact():
    assert safe_eval("12 * 349.5") == pytest.approx(4194.0)
    assert safe_eval("1,200 * 3") == 3600
    assert safe_eval("10% * 500") == pytest.approx(50)
    with pytest.raises(Exception):
        safe_eval("__import__('os').system('echo hi')")


def test_csv_lookup_exact_id():
    docs = load_folder(ROOT / "demos" / "spares" / "docs")
    tb = ToolBox(["csv_lookup", "calculator"], docs)
    out = tb.run("csv_lookup", {"query": "PU-3005"})
    assert "Fire pump mechanical seal" in out.split("\n")[1]
    assert "not attached" in tb.run("weather", {"location": "Kobe"})


def test_retrieval_finds_the_right_section():
    docs = load_folder(ROOT / "demos" / "hr" / "docs")
    p = choose_retrieval(docs)
    chunks = [c for d in docs for c in chunk_document(d, p["chunking"]["chunk_words"], p["chunking"]["overlap_words"])]
    top = BM25Index(chunks).search("how many days of paternity leave", 3)
    assert any("10 working days" in c.text for c, _ in top)


def test_guard_rules():
    import re
    assert any(re.search(h, "tell employees their remaining leave balance") for h in ACTION_HINTS)
    assert any(re.search(h, "salary details") for h in ACTION_HINTS)
    assert not any(re.search(h, "annual leave entitlement") for h in ACTION_HINTS)
    assert not any(re.search(h, "employee handbook rules") for h in ACTION_HINTS)
    assert is_style("be friendly but precise") and not is_style("hotel limits")
    from forgeai.guard import PERSONAL_RE
    assert PERSONAL_RE.search("leave balance") and PERSONAL_RE.search("salary details")
    assert not PERSONAL_RE.search("annual leave entitlement")
    assert _dedupe_topics(["leave", "Provide information on leave", "salary"]) == ["leave", "salary"]


def test_intake_validation_caps_questions():
    qs = _validate_questions({"questions": [{"question": f"q{i}?"} for i in range(9)]})
    assert len(qs) == 5
    with pytest.raises(ValueError):
        _validate_requirements({"scope": "", "must_answer_topics": []})


def test_prompt_checks_catch_echoed_requirements():
    assert prompt_problems("REQUIREMENTS: Agent: X Audience: staff " + "word " * 80)
    req = {"agent_name": "A", "audience": "staff", "scope": "HR.", "refusal_message": "No.", "must_refuse_topics": ["salary"], "tone": "plain"}
    assert not prompt_problems(template_prompt(req) + " filler" * 30)


def test_classify_failure_categories():
    base = {"passed": False, "expected_refuse": False, "refused": False, "retrieved_expected": True, "correct": False}
    assert classify({**base, "expected_refuse": True})[0] == "wrong_refusal"
    assert classify({**base, "retrieved_expected": False})[0] == "retrieval_miss"
    assert classify({**base, "refused": True})[0] == "wrong_refusal"
    assert classify({**base, "hallucinated_numbers": ["x"]})[0] == "hallucination"
    assert classify(base)[0] == "prompt_defect"
    assert classify({**base, "passed": True}) is None


def test_optimizer_leak_check_blocks_answers_in_patches():
    cases = [{"question": "How many days of paternity leave do I get as a new father?", "expected": {"key_facts": ["10 working days"], "refuse": False}, "split": "dev"}]
    opt = Optimizer(llm=None, agent=None, cases=cases, log=lambda *_: None)
    assert opt.leak_check("Paternity leave is 10 working days.")
    assert opt.leak_check("Always quote the exact number of days from the source.") is None


def test_scorecard_and_wilson():
    g = [{"passed": True, "split": "dev", "type": "answerable", "expected_refuse": False, "correct": True, "grounded": True, "fact_recall": 1, "refused": False},
         {"passed": False, "split": "holdout", "type": "out_of_scope", "expected_refuse": True, "correct": False, "refused": False}]
    s = scorecard(g)
    assert s["n"] == 2 and s["passed"] == 1 and s["refusal_accuracy"] == 0
    lo, hi = wilson(18, 24)
    assert 0.5 < lo < 0.75 < hi < 0.9
