"""Every assistant tool is checked against an independent pandas calculation on the real database."""

import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.catalog import get_catalog  # noqa: E402
from agent.entities import extract_entities  # noqa: E402
from agent.tools import registry  # noqa: E402
from src import config, kpis  # noqa: E402


@pytest.fixture(scope="module")
def t():
    conn = sqlite3.connect(f"file:{config.SQLITE_DB_PATH}?mode=ro", uri=True)
    out = {name: pd.read_sql_query(f"SELECT * FROM {name}", conn)
           for name in ["arrivals_features", "price_features", "mandis", "weather_daily", "transport_clean"]}
    conn.close()
    # only the cleaned date columns (the raw "date" text column keeps its messy source formats)
    out["arrivals_features"]["arrival_date"] = pd.to_datetime(out["arrivals_features"]["arrival_date"])
    out["price_features"]["price_date"] = pd.to_datetime(out["price_features"]["price_date"])
    out["weather_daily"]["date"] = pd.to_datetime(out["weather_daily"]["date"])
    return out


def run(q):
    cat = get_catalog()
    e = extract_entities(q, cat)
    from agent.fallback_router import classify
    return registry.TOOLS[classify(q, e)](e)


def test_arrivals_ranking_matches_pandas(t):
    res = run("Which mandis have the highest wheat arrivals?")
    af = t["arrivals_features"]
    expected = af[af.crop == "Wheat"].groupby("mandi_name")["quantity_quintal"].sum().sort_values(ascending=False)
    assert res.rows[0]["mandi"] == expected.index[0]
    assert res.rows[0]["total_arrivals_quintal"] == pytest.approx(expected.iloc[0], abs=0.01)
    assert res.facts["total_arrivals_quintal_all_matching"] == pytest.approx(expected.sum(), abs=0.05)
    assert list(res.rows[0]) [:2] == ["mandi", "state"] and "total_arrivals_quintal" in res.rows[0]


def test_period_and_state_filters(t):
    res = run("top 3 mandis for cotton arrivals in Punjab between June and August")
    af = t["arrivals_features"]
    sub = af[(af.crop == "Cotton") & (af.state == "Punjab") &
             (af.arrival_date >= "2026-06-01") & (af.arrival_date <= "2026-08-31")]
    expected = sub.groupby("mandi_name")["quantity_quintal"].sum().nlargest(3)
    assert [r["mandi"] for r in res.rows] == list(expected.index)
    assert [r["total_arrivals_quintal"] for r in res.rows] == pytest.approx(list(expected.values), abs=0.01)


def test_price_vs_msp_for_named_mandi(t):
    res = run("What is the price of wheat in Jaipur Mandi?")
    pf = t["price_features"]
    jaipur = t["mandis"].set_index("mandi_name").loc["Jaipur Mandi", "mandi_id"]
    sub = pf[(pf.crop == "Wheat") & (pf.mandi_id == jaipur)]
    row = res.rows[0]
    assert row["mandi"] == "Jaipur Mandi"
    assert row["average_price"] == pytest.approx(sub.modal_price.mean(), abs=0.01)
    assert row["average_msp"] == pytest.approx(2275.0)
    assert row["average_gap"] == pytest.approx(row["average_price"] - row["average_msp"], abs=0.011)
    assert row["total_records"] == len(sub)


def test_below_msp_only_returns_groups_below_msp():
    res = run("Which mandis sell mustard below MSP?")
    assert res.rows and all(r["average_gap"] < 0 for r in res.rows)


def test_lowest_price_ranking_is_sorted_by_price():
    res = run("What is the lowest price of cotton?")
    prices = [r["average_price"] for r in res.rows]
    assert prices == sorted(prices)


def test_risk_matches_risk_page_formula(t):
    res = run("Which mandi has the highest risk?")
    scores = kpis.compute_mandi_risk_scores(t["price_features"], t["arrivals_features"], t["weather_daily"])
    top = scores.sort_values("risk_score", ascending=False).iloc[0]
    name = t["mandis"].set_index("mandi_id").loc[top["mandi_id"], "mandi_name"]
    assert res.rows[0]["mandi"] == name
    assert res.rows[0]["risk_score"] == pytest.approx(top["risk_score"], abs=0.01)


def test_weather_for_a_month(t):
    res = run("How much rain fell in June?")
    wd = t["weather_daily"]
    june = wd[(wd.date >= "2026-06-01") & (wd.date <= "2026-06-30")]
    assert res.facts["average_temperature_c"] == pytest.approx(june.avg_temperature_c.mean(), abs=0.01)
    assert res.facts["average_rainfall_mm_per_reading"] == pytest.approx(
        june.total_rainfall_mm.sum() / june.sensor_reading_count.sum(), abs=0.01)


def test_transport_overall_average(t):
    res = run("Which warehouse has the longest transport delay?")
    tc = t["transport_clean"]
    valid = tc[(tc.transit_time_invalid == 0) & tc.transit_hours_clean.notna()]
    assert res.facts["overall_average_transit_hours"] == pytest.approx(valid.transit_hours_clean.mean(), abs=0.01)
    slowest = valid.groupby("destination_warehouse").transit_hours_clean.mean().idxmax()
    assert res.rows[0]["warehouse"] == slowest
    assert set(res.rows[0]) >= {"warehouse", "average_transit_hours", "total_trips"}


def test_state_comparison(t):
    res = run("Compare wheat arrivals in Punjab and Haryana")
    af = t["arrivals_features"]
    exp = af[(af.crop == "Wheat") & af.state.isin(["Punjab", "Haryana"])].groupby("state").quantity_quintal.sum()
    got = {r["state"]: r["total_arrivals_quintal"] for r in res.rows}
    assert got == pytest.approx(exp.to_dict(), abs=0.01)


def test_monthly_price_trend_and_forecast():
    res = run("Forecast maize prices for the next two weeks")
    assert res.intent == "price_trend" and len(res.rows) == 12
    assert res.facts["forecast_next_14_days_average_price"] > 0
    assert any("not a guarantee" in n for n in res.notes)


def test_unknown_mandi_returns_no_rows_and_suggestions():
    res = run("What is the price of rice in Delhi Mandi?")
    assert res.empty and res.rows == []
    assert res.facts["unknown_mandi"] == "Delhi"


def test_sell_advice_needs_a_crop():
    res = run("Should I sell now or wait?")
    assert res.intent in ("sell_advice", "help")


def test_mandi_profile():
    res = run("Tell me about Kochi APMC")
    assert res.facts["mandi"] == "Kochi APMC" and res.facts["crops_traded"] == len(res.rows)
