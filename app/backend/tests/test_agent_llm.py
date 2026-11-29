"""
OpenRouter behaviour, fully simulated (no network, no real key):
success, code-fenced JSON, invented numbers, timeouts, 429/500, broken JSON, circuit breaker,
and the key never leaking into logs or responses.
"""

import json
import logging
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import assistant, grounding, llm_client  # noqa: E402
from agent.catalog import get_catalog  # noqa: E402
from agent.entities import extract_entities  # noqa: E402
from agent.tools.arrivals import arrivals_ranking  # noqa: E402

FAKE_KEY = "sk-or-test-NOT-A-REAL-KEY-123"
Q = "Which mandis have the highest wheat arrivals?"


class FakeResp:
    def __init__(self, status=200, content=None, raw=None):
        self.status_code = status
        self._raw = raw if raw is not None else {"choices": [{"message": {"content": content}}]}

    def json(self):
        if isinstance(self._raw, Exception):
            raise self._raw
        return self._raw


class FakeOpenRouter:
    """Returns scripted replies; records calls. 'planner'/'explainer' picked from the system prompt."""

    def __init__(self, planner=None, explainer=None):
        self.planner, self.explainer, self.calls = planner, explainer, []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        role = "planner" if json["messages"][0]["content"].startswith("You route") else "explainer"
        step = getattr(self, role)
        out = step.pop(0) if isinstance(step, list) else step
        if isinstance(out, Exception):
            raise out
        return out


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEY)
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)
    llm_client.reset_breaker()
    yield
    llm_client.reset_breaker()


def use(monkeypatch, fake):
    monkeypatch.setattr(llm_client.requests, "post", fake.post)
    return fake


def top_wheat():
    e = extract_entities(Q, get_catalog())
    return arrivals_ranking(e).rows[0]


def planner_json(**kw):
    base = {"intent": "arrivals", "crops": ["Wheat"], "mandis": [], "states": [], "warehouse": None,
            "month_from": None, "month_to": None, "top_n": None, "order": "highest",
            "below_msp": False, "above_msp": False, "forecast": False}
    base.update(kw)
    return json.dumps(base)


# ------------------------------------------------------------------ happy path
def test_llm_answer_used_when_grounded(monkeypatch):
    top = top_wheat()
    fake = use(monkeypatch, FakeOpenRouter(
        planner=FakeResp(content="```json\n" + planner_json() + "\n```"),       # code fences are handled
        explainer=FakeResp(content=f"{top['mandi']} received the most wheat: {top['total_arrivals_quintal']:,} quintals.")))
    r = assistant.answer(Q)
    assert r["source"] == "llm" and r["notice"] is None
    assert top["mandi"] in r["answer"]
    assert r["intent"] == "arrivals" and r["data"][0]["mandi"] == top["mandi"]
    # keywords already found crop + topic, so the planner is skipped (saves free-tier calls): 1 call = explainer
    assert len(fake.calls) == 1
    assert fake.calls[0]["timeout"] == (5.0, 20.0)
    assert fake.calls[0]["headers"]["Authorization"] == f"Bearer {FAKE_KEY}"


def test_llm_plan_fills_in_what_keywords_missed(monkeypatch):
    # keyword matching finds no crop in this phrasing; the validated LLM plan supplies it
    use(monkeypatch, FakeOpenRouter(
        planner=FakeResp(content=planner_json(intent="prices", crops=["Mustard"], below_msp=True, order=None)),
        explainer=FakeResp(content="Here are the results.")))
    r = assistant.answer("Where is the yellow oilseed crop selling under the government floor price?")
    assert r["intent"] == "prices"
    assert r["filters"]["crops"] == ["Mustard"] and r["filters"]["below_msp_only"] is True


def test_llm_plan_values_outside_catalog_are_dropped(monkeypatch):
    use(monkeypatch, FakeOpenRouter(
        planner=FakeResp(content=planner_json(crops=["Pineapple"], mandis=["Atlantis Mandi"], states=["Goa"])),
        explainer=FakeResp(content="ok")))
    r = assistant.answer("show arrivals")
    assert "crops" not in r["filters"] and "mandis" not in r["filters"] and "states" not in r["filters"]


# ------------------------------------------------------------------ grounding
def test_invented_number_is_rejected(monkeypatch):
    use(monkeypatch, FakeOpenRouter(
        planner=FakeResp(content=planner_json()),
        explainer=FakeResp(content="Solapur Mandi received 98,765 quintals of wheat at ₹3,141 per quintal.")))
    r = assistant.answer(Q)
    assert r["source"] == "database"
    assert r["notice"] == assistant.NOTICE_REJECTED
    assert "98,765" not in r["answer"]


def test_grounding_rules():
    facts = {"average_price": 2537.08, "gap": -44.57, "date": "2026-06-30", "pct": 39.84}
    assert grounding.check("Average ₹2,537.08, about 2,537 or 2,540; gap 44.57; 39.84%; 30 June 2026", facts).ok
    assert grounding.check("Top 5 mandis", facts).ok                      # small counters allowed
    assert not grounding.check("Average ₹2,900", facts).ok
    assert grounding.extract_numbers("1,23,456.5 and 12,345 and -7") == [123456.5, 12345.0, -7.0]


# ------------------------------------------------------------------ failures -> database answer
@pytest.mark.parametrize("failure", [
    requests.Timeout("read timed out"),
    requests.ConnectionError("dns failure"),
    FakeResp(status=500, content=None),
    FakeResp(status=503, content=None),
    FakeResp(status=401, content=None),
])
def test_unavailable_llm_falls_back_to_database(monkeypatch, failure):
    use(monkeypatch, FakeOpenRouter(planner=[failure, failure], explainer=[failure, failure]))
    r = assistant.answer(Q)
    assert r["source"] == "database"
    assert r["notice"] == assistant.NOTICE_UNAVAILABLE
    assert r["intent"] == "arrivals" and r["data"]          # still a full, correct answer
    assert top_wheat()["mandi"] in r["answer"]


def test_retry_once_on_rate_limit_then_succeed(monkeypatch):
    top = top_wheat()
    fake = use(monkeypatch, FakeOpenRouter(
        planner=FakeResp(content=planner_json()),
        explainer=[FakeResp(status=429), FakeResp(content=f"{top['mandi']}: {top['total_arrivals_quintal']} quintals")]))
    r = assistant.answer(Q)
    assert r["source"] == "llm"
    assert len(fake.calls) == 2          # explainer: 429, then retried once and succeeded


def test_broken_planner_json_uses_keyword_router(monkeypatch):
    top = top_wheat()
    use(monkeypatch, FakeOpenRouter(
        planner=FakeResp(content="Sure! The intent is arrivals for wheat."),
        explainer=FakeResp(content=f"{top['mandi']} leads with {top['total_arrivals_quintal']} quintals.")))
    r = assistant.answer(Q)
    assert r["intent"] == "arrivals" and r["notice"] is None


def test_malformed_200_response(monkeypatch):
    use(monkeypatch, FakeOpenRouter(planner=FakeResp(raw={"unexpected": True}),
                                    explainer=FakeResp(raw=ValueError("not json"))))
    r = assistant.answer(Q)
    assert r["source"] == "database" and r["data"]


def test_no_key_means_database_mode_without_network(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    fake = use(monkeypatch, FakeOpenRouter())
    r = assistant.answer(Q)
    assert r["source"] == "database" and r["notice"] is None
    assert fake.calls == []


def test_circuit_breaker_skips_llm_after_repeated_failures(monkeypatch):
    monkeypatch.setenv("OPENROUTER_BREAKER_THRESHOLD", "2")
    fake = use(monkeypatch, FakeOpenRouter(planner=requests.Timeout("x"), explainer=requests.Timeout("x")))
    assistant.answer(Q)            # planner fails (2 attempts) -> 1 breaker failure
    assistant.answer(Q)            # planner fails again -> breaker opens
    calls_before = len(fake.calls)
    r = assistant.answer(Q)        # breaker open: no network call at all
    assert len(fake.calls) == calls_before
    assert r["source"] == "database" and r["notice"] == assistant.NOTICE_UNAVAILABLE


def test_key_never_logged_or_returned(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    use(monkeypatch, FakeOpenRouter(planner=FakeResp(status=500), explainer=FakeResp(status=500)))
    r = assistant.answer(Q)
    assert FAKE_KEY not in caplog.text
    assert FAKE_KEY not in json.dumps(r, default=str)
