"""Risk-band boundaries: every score 0-100 gets exactly one category (no gaps, no overlaps)."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import kpis  # noqa: E402


@pytest.mark.parametrize("score, band", [
    (0, "Low"), (15, "Low"), (30, "Low"),
    (30.01, "Medium"), (30.19, "Medium"),   # 30.19 = Kochi Mandi, previously "Unknown"
    (30.5, "Medium"), (60, "Medium"),
    (60.01, "High"), (60.5, "High"), (80, "High"),
    (80.01, "Critical"), (80.5, "Critical"), (100, "Critical"),
])
def test_boundaries(score, band):
    assert kpis.classify_risk(score) == band


def test_no_gaps_anywhere_between_0_and_100():
    for s in np.round(np.arange(0, 100.001, 0.01), 2):
        assert kpis.classify_risk(float(s)) in {"Low", "Medium", "High", "Critical"}, s


def test_missing_score_is_unknown():
    assert kpis.classify_risk(float("nan")) == "Unknown"
    assert kpis.classify_risk(None) == "Unknown"


def test_every_mandi_in_the_database_gets_a_band():
    from src.api.service import market_service
    risk = market_service.get_risk_analytics()
    cats = {r["mandi_name"]: r["risk_category"] for r in risk["risk_rankings"]}
    assert "Unknown" not in cats.values()
    assert cats["Kochi Mandi"] == "Medium"
    assert sum(risk["category_counts"].values()) == len(cats) == 57
