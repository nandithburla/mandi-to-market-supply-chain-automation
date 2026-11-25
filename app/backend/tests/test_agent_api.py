"""API contract for the assistant and the health endpoint; proves Streamlit/Plotly are not needed."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.api import app  # noqa: E402

client = TestClient(app)


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


def ask(q):
    return client.post("/api/agent/query", json={"query": q})


def test_streamlit_and_plotly_are_not_imported():
    for mod in ("streamlit", "plotly"):
        assert mod not in sys.modules, f"{mod} was imported by the application"


def test_response_contract_keeps_old_fields_and_adds_new_ones():
    r = ask("Which mandis have the highest wheat arrivals?")
    assert r.status_code == 200
    body = r.json()
    for key in ("answer", "intent", "data", "chart"):          # original contract
        assert key in body
    for key in ("source", "filters", "notice", "chart_hint"):  # additions
        assert key in body
    assert body["chart"] is None and body["source"] == "database"


@pytest.mark.parametrize("q, intent, keys", [
    ("Which mandis have the highest wheat arrivals?", "arrivals", {"mandi", "total_arrivals_quintal"}),
    ("Which mandis have wheat prices below MSP?", "prices", {"mandi", "average_price", "average_msp"}),
    ("Show transport delays", "transport", {"warehouse", "average_transit_hours"}),
])
def test_existing_intents_keep_the_data_fields_the_react_charts_use(q, intent, keys):
    body = ask(q).json()
    assert body["intent"] == intent
    assert keys <= set(body["data"][0])


def test_empty_and_too_long_questions_are_rejected():
    assert ask("   ").status_code == 400
    assert ask("x" * 501).status_code == 422
    assert ask("x" * 500).status_code == 200


def test_health_reports_ai_status_without_the_key(monkeypatch):
    body = client.get("/api/health").json()
    assert body["database"]["status"] == "healthy"
    assert body["ai"] == {"llm_configured": False, "model": None}
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secret-value")
    body = client.get("/api/health").json()
    assert body["ai"]["llm_configured"] is True
    assert "sk-or-secret-value" not in str(body)


@pytest.mark.parametrize("q", [
    "Hello", "Which mandi has the highest risk?", "Does rainfall affect arrivals?",
    "Tell me about Jaipur Mandi", "Should I sell my wheat now or wait?", "What is the price of rice in Delhi Mandi?",
    "Compare wheat arrivals in Punjab and Haryana", "How much rain fell in June?", "!!!", "1234",
])
def test_every_kind_of_question_returns_an_answer(q):
    r = ask(q)
    assert r.status_code == 200 and r.json()["answer"].strip()
