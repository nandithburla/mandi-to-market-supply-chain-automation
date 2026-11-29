"""Entity extraction and keyword routing (no AI service involved)."""

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.catalog import get_catalog  # noqa: E402
from agent.entities import extract_entities  # noqa: E402
from agent.fallback_router import classify  # noqa: E402


@pytest.fixture(scope="module")
def cat():
    return get_catalog()


def ents(q, cat):
    return extract_entities(q, cat)


def test_catalog_is_loaded_from_database(cat):
    assert set(cat.crops) == {"Basmati", "Cotton", "Maize", "Mustard", "Rice", "Sugarcane", "Wheat"}
    assert len(cat.mandis) == 57
    assert "Jaipur Mandi" in {m.name for m in cat.mandis}   # was missing from the old hard-coded list
    assert set(cat.states) == {"Haryana", "Punjab", "Uttar Pradesh"}
    assert cat.date_min == date(2026, 1, 1) and cat.date_max == date(2026, 12, 8)


@pytest.mark.parametrize("q, crops", [
    ("kanak arrivals kitni hai?", ["Wheat"]),
    ("गेहूं का भाव क्या है?", ["Wheat"]),
    ("makki price", ["Maize"]),
    ("narma below msp", ["Cotton"]),
    ("dhaan and chawal arrivals", ["Rice"]),
    ("ganne ka rate", ["Sugarcane"]),
    ("compare wheat and mustard prices", ["Wheat", "Mustard"]),
    ("what is the weather", []),
])
def test_crop_synonyms(cat, q, crops):
    assert ents(q, cat).crops == crops


def test_exact_and_city_mandi_matching(cat):
    assert [m.name for m in ents("price of wheat in Jaipur Mandi", cat).mandis] == ["Jaipur Mandi"]
    assert [m.name for m in ents("wheat price in jaipur", cat).mandis] == ["Jaipur Mandi"]
    assert sorted(m.name for m in ents("arrivals at kochi", cat).mandis) == ["Kochi APMC", "Kochi Mandi"]
    assert [m.name for m in ents("tell me about Nangloi Jat Grain Market", cat).mandis] == ["Nangloi Jat Grain Market"]


def test_unknown_mandi_is_reported_not_guessed(cat):
    e = ents("What is the price of rice in Delhi Mandi?", cat)
    assert e.mandis == [] and e.unknown_mandi == "Delhi"
    assert e.crops == ["Rice"]


def test_states_and_up_abbreviation(cat):
    assert ents("Compare wheat arrivals in Punjab and Haryana", cat).states == ["Haryana", "Punjab"]
    assert ents("sugarcane in UP", cat).states == ["Uttar Pradesh"]
    assert ents("show up the prices", cat).states == []          # lower-case "up" is just a word


@pytest.mark.parametrize("q, start, end", [
    ("rain in June", date(2026, 6, 1), date(2026, 6, 30)),
    ("arrivals between June and August", date(2026, 6, 1), date(2026, 8, 31)),
    ("prices in the last 3 months", date(2026, 9, 10), date(2026, 12, 8)),
    ("arrivals last week", date(2026, 12, 2), date(2026, 12, 8)),
    ("since October", date(2026, 10, 1), date(2026, 12, 8)),
    ("December prices", date(2026, 12, 1), date(2026, 12, 8)),   # clipped to the end of the data
])
def test_periods(cat, q, start, end):
    e = ents(q, cat)
    assert (e.date_from, e.date_to) == (start, end)


def test_may_only_counts_as_a_month_in_context(cat):
    assert ents("may I know wheat prices", cat).date_from is None
    assert ents("wheat prices in may", cat).date_from == date(2026, 5, 1)


def test_ranking_instructions(cat):
    e = ents("top 3 mandis for cotton arrivals", cat)
    assert e.top_n == 3 and e.order == "desc"
    assert ents("lowest price of cotton", cat).order == "asc"
    e = ents("Which mandis sell mustard below MSP?", cat)
    assert e.below_msp and not e.above_msp
    assert ents("forecast maize prices for next two weeks", cat).forecast


@pytest.mark.parametrize("q, intent", [
    ("Which mandis have the highest wheat arrivals?", "arrivals"),
    ("What is the price of wheat in Jaipur Mandi?", "prices"),
    ("Which mandis sell mustard below MSP?", "prices"),
    ("Show me the price trend of maize in the last 3 months", "price_trend"),
    ("Forecast maize prices", "price_trend"),
    ("How did sugarcane arrivals change month by month?", "arrivals_trend"),
    ("Compare wheat arrivals in Punjab and Haryana", "arrivals_comparison"),
    ("Which mandi has the highest risk?", "risk"),
    ("How much rain fell in June?", "weather"),
    ("Does rainfall affect arrivals?", "weather_impact"),
    ("Which warehouse has the longest transport delay?", "transport"),
    ("Should I sell my wheat now or wait?", "sell_advice"),
    ("Tell me about Kochi APMC", "mandi_profile"),
    # greetings / "what can you do" are answered by agent/conversation.py before the router runs;
    # the router itself still labels them "help"
    ("Hello", "help"),
    ("What can you do?", "help"),
    ("kanak arrivals kitni hai?", "arrivals"),
    ("गेहूं का भाव क्या है?", "prices"),
    # changed 2026-11-29 (owner request): questions outside the data are "unsupported" and get an
    # explanation of the limitation instead of the generic dataset description
    ("what is the capital of France", "unsupported"),
])
def test_keyword_router(cat, q, intent):
    assert classify(q, ents(q, cat)) == intent
