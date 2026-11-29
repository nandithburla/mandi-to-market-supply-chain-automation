"""
Conversational behaviour, date coverage, new tools and LLM routing of the improved assistant (2026-11-29).

Database-only mode unless a test injects a fake OpenRouter (no network, no real key). Every expected
number is recomputed independently from the database here, never hard-coded.
"""

import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import assistant, llm_client  # noqa: E402
from agent.catalog import get_catalog  # noqa: E402
from agent.entities import extract_entities, fmt_date  # noqa: E402
from src import config  # noqa: E402


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    llm_client.reset_breaker()
    yield
    llm_client.reset_breaker()


def db_one(sql, params=()):
    conn = sqlite3.connect(f"file:{config.SQLITE_DB_PATH}?mode=ro", uri=True)
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


CAT = get_catalog()
LO, HI = fmt_date(CAT.date_min), fmt_date(CAT.date_max)


# ------------------------------------------------------------------ 1. conversation
@pytest.mark.parametrize("msg, expected", [
    ("Hello", "Hello! How can I help you today?"),
    ("hello", "Hello! How can I help you today?"),
    ("Hi", "Hi! What would you like to know about the mandi market today?"),
    ("Hi, how are you?", "I'm doing well"),
    ("Thank you", "You're welcome! Let me know if you need anything else."),
    ("thanks a lot", "You're welcome!"),
    ("bye", "Goodbye!"),
    ("who are you?", "Mandi-to-Market AI Agri Assistant"),
    ("namaste", "Namaste!"),
])
def test_small_talk_is_conversational(msg, expected):
    r = assistant.answer(msg)
    assert r["intent"] == "conversation" and expected in r["answer"]
    assert r["data"] is None and r["source"] is None            # no database tool, no "Database" badge
    assert "57 mandis" not in r["answer"]                       # no dataset dump for a greeting


def test_what_can_you_do_lists_real_capabilities():
    r = assistant.answer("What can you do?")
    assert r["intent"] == "conversation" and r["facts"]["kind"] == "capabilities"
    for word in ("Arrivals", "Turnover", "MSP", "Seasons", "Weather", "Transport", LO, HI):
        assert word in r["answer"]
    for crop in CAT.crops:
        assert crop in r["answer"]


def test_greeting_with_a_data_question_answers_the_data():
    r = assistant.answer("Hi, which mandi has the highest wheat arrivals?")
    assert r["intent"] == "arrivals"


def test_returning_greeting_is_not_repeated():
    r = assistant.answer("hello", history=["Which mandi has the highest wheat arrivals?"])
    assert "Hello again" in r["answer"]


# ------------------------------------------------------------------ 2. date coverage
def test_year_outside_database_is_explained_not_replaced():
    r = assistant.answer("Which mandi had the highest turnover in 2025?")
    assert r["intent"] == "out_of_range" and r["data"] is None
    assert f"contains records from {LO} to {HI}" in r["answer"]
    assert "does not contain 2025 records" in r["answer"]
    assert "highest-turnover mandi for 2025" in r["answer"]
    assert r["filters"]["requested_period"]["coverage"] == "none"


def test_yes_after_out_of_range_uses_the_available_period():
    r = assistant.answer("yes", history=["Which mandi had the highest turnover in 2025?"])
    assert r["intent"] == "turnover" and r["data"]


def test_partial_coverage_is_clipped_and_explained():
    r = assistant.answer("Which mandi had the highest wheat arrivals between 2025 and 2026?")
    assert r["intent"] == "arrivals"
    assert r["filters"]["requested_period"]["coverage"] == "partial"
    assert r["filters"]["period"]["from"] == CAT.date_min.isoformat()
    assert "only covers" in r["answer"] and "2025–2026" in r["answer"]


def test_month_and_year_inside_coverage():
    e = extract_entities("wheat arrivals in March 2026", CAT)
    assert (e.date_from.isoformat(), e.date_to.isoformat(), e.coverage) == ("2026-03-01", "2026-03-31", "full")


def test_month_without_year_says_which_year_was_used():
    r = assistant.answer("Which mandi had the highest wheat arrivals in June?")
    assert f"June {CAT.date_max.year}" in r["answer"] and "No year was given" in r["answer"]


def test_latest_means_latest_in_database():
    r = assistant.answer("What is the current price of wheat?")
    assert r["intent"] == "prices"
    assert "not today's live market" in r["answer"]
    assert r["filters"]["period"]["to"] == CAT.date_max.isoformat()


def test_latest_date_question_reads_database():
    r = assistant.answer("What is the latest date available in your database?")
    mx = db_one("SELECT MAX(date(arrival_date)) FROM arrivals_features")[0]
    assert r["intent"] == "data_coverage" and r["facts"]["latest_date"] == mx
    assert fmt_date(CAT.date_max) in r["answer"]


# ------------------------------------------------------------------ 3. new tools and routing
def test_turnover_matches_dashboard_market_value():
    r = assistant.answer("Which mandi has the highest turnover?")
    total = db_one("SELECT SUM(estimated_market_value) FROM market_value")[0]
    top = db_one("SELECT mandi_name, SUM(estimated_market_value) v FROM market_value GROUP BY mandi_id "
                 "ORDER BY v DESC LIMIT 1")
    assert r["intent"] == "turnover"
    assert r["facts"]["total_estimated_market_value_rs"] == pytest.approx(total, abs=0.05)
    assert r["data"][0]["mandi"] == top[0]
    assert r["data"][0]["estimated_turnover_rs"] == pytest.approx(top[1], abs=0.05)
    assert "estimate" in r["answer"].lower()


def test_highest_wheat_arrivals_answer_format():
    r = assistant.answer("Which mandi has the highest wheat arrivals?")
    top = db_one("SELECT mandi_name, SUM(quantity_quintal) q FROM arrivals_features WHERE crop='Wheat' "
                 "GROUP BY mandi_name ORDER BY q DESC LIMIT 1")
    assert r["answer"].startswith(f"The mandi with the highest wheat arrivals is {top[0]}.")
    for part in ("• Total arrivals:", "• Location:", "• Period:", "based on the available database records"):
        assert part in r["answer"]


def test_compare_two_unnamed_mandis_asks_for_clarification():
    r = assistant.answer("Compare wheat arrivals between two mandis.")
    assert r["intent"] == "clarify" and "Which two mandis" in r["answer"]
    assert len(r["facts"]["suggested_mandis"]) == 2


def test_compare_two_named_mandis():
    a, b = [m.name for m in CAT.mandis[:2]]
    r = assistant.answer(f"Compare wheat arrivals in {a} and {b}")
    assert r["intent"] == "arrivals_comparison" and {x["mandi"] for x in r["data"]} == {a, b}


def test_crop_list_comes_from_database():
    r = assistant.answer("Which crops are available in the database?")
    assert r["intent"] == "crop_list" and sorted(r["facts"]["crops"]) == sorted(CAT.crops)


def test_rabi_season_separates_knowledge_from_data():
    r = assistant.answer("Which crops belong to the Rabi season?")
    assert r["intent"] == "season"
    assert {row["crop"] for row in r["data"]} == {"Wheat", "Mustard"} & set(CAT.crops)
    assert "general agricultural knowledge" in r["answer"].lower()
    assert "From the database" in r["answer"]


def test_unsupported_question_explains_limitation():
    r = assistant.answer("Who won the cricket world cup?")
    assert r["intent"] == "unsupported" and "can't answer" in r["answer"]


@pytest.mark.parametrize("q, crop", [("highest wheet arrivals", "Wheat"), ("mustrd price", "Mustard"),
                                     ("maize vs cottn arrivals", "Cotton")])
def test_spelling_mistakes(q, crop):
    assert crop in extract_entities(q, CAT).crops


@pytest.mark.parametrize("q", ["price trend", "which crops belong to the rabi season", "rise in rates"])
def test_spelling_matcher_does_not_invent_crops(q):
    assert extract_entities(q, CAT).crops == []


def test_follow_up_keeps_previous_topic():
    r = assistant.answer("what about rice?", history=["Which mandi has the highest wheat arrivals?"])
    assert r["intent"] == "arrivals" and r["filters"]["crops"] == ["Rice"]


def test_sell_without_crop_asks_which_crop():
    r = assistant.answer("Should I sell now or wait?")
    assert r["intent"] == "sell_advice" and "Which crop" in r["answer"]


# ------------------------------------------------------------------ 4. LLM path (fake OpenRouter)
class _Resp:
    def __init__(self, content):
        self.status_code, self._c = 200, content

    def json(self):
        return {"choices": [{"message": {"content": self._c}}]}


def test_llm_plan_with_year_outside_data_is_not_clamped(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-NOT-A-REAL-KEY")
    plan = {"intent": "arrivals", "crops": ["Wheat"], "mandis": [], "states": [], "warehouse": None,
            "month_from": "2025-03", "month_to": "2025-03", "top_n": None, "order": "highest",
            "below_msp": False, "above_msp": False, "forecast": False}
    monkeypatch.setattr(llm_client.requests, "post", lambda *a, **k: _Resp(json.dumps(plan)))
    r = assistant.answer("top mandi last spring")      # keywords find no crop/period, so the planner runs and supplies 2025
    assert r["intent"] == "out_of_range" and "March 2025" in r["answer"]


def test_llm_is_not_called_for_greetings(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-NOT-A-REAL-KEY")
    calls = []
    monkeypatch.setattr(llm_client.requests, "post", lambda *a, **k: calls.append(1))
    assert assistant.answer("hello")["intent"] == "conversation" and calls == []
