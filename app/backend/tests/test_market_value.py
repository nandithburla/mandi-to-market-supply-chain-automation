"""Market value (Rule A): average price records per (mandi, crop, date), then join.

Every arrival appears at most once in market_value and is valued at most once, no matter how
many price records exist for its mandi, crop and day.
"""

import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config, kpis  # noqa: E402
from src.feature_engineering import average_daily_prices, build_market_value  # noqa: E402

D1, D2 = pd.Timestamp("2026-06-01"), pd.Timestamp("2026-06-02")


def arrivals(*rows):
    return pd.DataFrame(rows, columns=["arrival_id", "mandi_id", "crop", "arrival_date", "quantity_quintal"])


def prices(*rows):
    df = pd.DataFrame(rows, columns=["price_id", "mandi_id", "crop", "price_date", "modal_price", "msp_per_quintal"])
    df["msp_gap"] = df["modal_price"] - df["msp_per_quintal"]
    return df


ARR = arrivals(("A1", "M1", "Wheat", D1, 10.0), ("A2", "M1", "Wheat", D1, 5.0), ("A3", "M2", "Wheat", D1, 7.0))
THREE_PRICES = prices(("P1", "M1", "Wheat", D1, 2000.0, 2200.0), ("P2", "M1", "Wheat", D1, 2100.0, 2200.0),
                      ("P3", "M1", "Wheat", D1, 2400.0, 2200.0))


# ---------------------------------------------------------------- the rule itself (synthetic data)
def test_one_row_per_arrival_even_with_three_prices():
    mv = build_market_value(ARR, THREE_PRICES)
    assert len(mv) == len(ARR) == 3
    assert mv["arrival_id"].is_unique


def test_value_uses_the_average_price_once():
    mv = build_market_value(ARR, THREE_PRICES).set_index("arrival_id")
    avg = (2000 + 2100 + 2400) / 3
    assert mv.loc["A1", "modal_price"] == pytest.approx(avg)
    assert mv.loc["A1", "estimated_market_value"] == pytest.approx(10 * avg)
    assert mv.loc["A2", "estimated_market_value"] == pytest.approx(5 * avg)
    assert mv.loc["A1", "price_records_averaged"] == 3
    # the old many-to-many join would have counted (10 + 5) x (2000 + 2100 + 2400)
    assert kpis.total_market_value(mv.reset_index()) == pytest.approx(15 * avg)


def test_more_price_records_cannot_multiply_an_arrival():
    one = build_market_value(ARR, THREE_PRICES.iloc[:1])
    copies = build_market_value(ARR, pd.concat([THREE_PRICES.iloc[:1]] * 4, ignore_index=True))
    assert len(one) == len(copies) == len(ARR)
    assert kpis.total_market_value(one) == pytest.approx(kpis.total_market_value(copies))


def test_arrival_without_a_price_is_kept_but_not_valued():
    mv = build_market_value(ARR, THREE_PRICES).set_index("arrival_id")
    assert np.isnan(mv.loc["A3", "modal_price"]) and np.isnan(mv.loc["A3", "estimated_market_value"])
    assert kpis.market_value_coverage_pct(mv.reset_index()) == pytest.approx(15 / 22 * 100)


def test_msp_gap_recomputed_from_average_price():
    daily = average_daily_prices(THREE_PRICES).iloc[0]
    assert daily["modal_price"] == pytest.approx(2166.6667, abs=1e-3)
    assert daily["msp_gap"] == pytest.approx(2166.6667 - 2200, abs=1e-3)
    assert bool(daily["below_msp"]) is True


def test_price_records_without_mandi_are_ignored_and_days_kept_separate():
    p = pd.concat([THREE_PRICES, prices(("P4", None, "Wheat", D1, 9999.0, 2200.0),
                                        ("P5", "M1", "Wheat", D2, 2500.0, 2200.0))], ignore_index=True)
    daily = average_daily_prices(p)
    assert len(daily) == 2                                   # (M1, D1) and (M1, D2); no NaN-mandi key
    mv = build_market_value(ARR, p).set_index("arrival_id")
    assert mv.loc["A1", "modal_price"] == pytest.approx((2000 + 2100 + 2400) / 3)   # 9999 not used


# ---------------------------------------------------------------- the real database
@pytest.fixture(scope="module")
def db():
    conn = sqlite3.connect(f"file:{config.SQLITE_DB_PATH}?mode=ro", uri=True)
    yield conn
    conn.close()


def test_database_has_at_most_one_market_value_row_per_arrival(db):
    n_arr = db.execute("SELECT COUNT(*) FROM arrivals_features").fetchone()[0]
    n_mv, n_ids = db.execute("SELECT COUNT(*), COUNT(DISTINCT arrival_id) FROM market_value").fetchone()
    assert n_mv == n_ids == n_arr


def test_database_values_equal_quantity_times_average_daily_price(db):
    mv = pd.read_sql_query("SELECT arrival_id, mandi_id, crop, arrival_date, quantity_quintal, "
                           "estimated_market_value FROM market_value", db)
    avg = (pd.read_sql_query("SELECT mandi_id, crop, price_date AS arrival_date, modal_price FROM price_features "
                             "WHERE mandi_id IS NOT NULL", db)
           .groupby(["mandi_id", "crop", "arrival_date"])["modal_price"].mean().rename("avg").reset_index())
    j = mv.merge(avg, on=["mandi_id", "crop", "arrival_date"], how="left")
    assert len(j) == len(mv)
    expected = j["quantity_quintal"] * j["avg"]
    assert np.allclose(j["estimated_market_value"].fillna(-1), expected.fillna(-1), rtol=1e-9)
    assert mv["estimated_market_value"].sum() == pytest.approx(1_709_974_199.00, abs=1.0)


def test_coverage_is_reported(db):
    mv = pd.read_sql_query("SELECT quantity_quintal, modal_price FROM market_value", db)
    assert kpis.market_value_coverage_pct(mv) == pytest.approx(9.08, abs=0.01)


def test_per_mandi_view_does_not_repeat_arrivals(db):
    view_total = db.execute("SELECT SUM(total_arrivals_quintal) FROM vw_mandi_performance").fetchone()[0]
    real_total = db.execute("SELECT SUM(quantity_quintal) FROM arrivals_features").fetchone()[0]
    assert view_total == pytest.approx(real_total, rel=1e-12)
    view_value = db.execute("SELECT SUM(total_estimated_market_value) FROM vw_mandi_performance").fetchone()[0]
    mv_value = db.execute("SELECT SUM(estimated_market_value) FROM market_value").fetchone()[0]
    assert view_value == pytest.approx(mv_value, rel=1e-12)


def test_overview_api_labels_the_estimate_and_its_coverage():
    from fastapi.testclient import TestClient
    from src.api import app
    k = TestClient(app).get("/api/overview").json()["kpis"]
    assert k["total_market_value"] == pytest.approx(1_709_974_199.00, abs=1.0)
    assert k["market_value_coverage_pct"] == pytest.approx(9.1, abs=0.05)
    assert "not transaction revenue" in k["market_value_basis"]
