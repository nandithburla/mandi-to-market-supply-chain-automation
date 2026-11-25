"""Mandi risk tool: reuses the exact risk-score formula of the dashboard's Risk page."""

from __future__ import annotations

import pandas as pd

from agent.entities import Entities
from agent.tools.base import ToolResult, limit_of, query_df, r2, unknown_mandi_result


def _load(sql: str, date_col: str) -> pd.DataFrame:
    df = query_df(sql)
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    return df


def risk_ranking(ents: Entities) -> ToolResult:
    if ents.unknown_mandi:
        return unknown_mandi_result("risk", ents)
    from src import config, kpis

    pf = _load("SELECT mandi_id, modal_price, msp_gap_pct, price_date FROM price_features", "price_date")
    af = _load("SELECT mandi_id, quantity_quintal, arrival_date FROM arrivals_features", "arrival_date")
    wd = _load("SELECT date, total_rainfall_mm FROM weather_daily", "date")
    mandis = query_df("SELECT mandi_id, mandi_name, district, state FROM mandis")

    scores = kpis.compute_mandi_risk_scores(pf, af, wd).merge(mandis, on="mandi_id", how="left")
    category_counts = scores["risk_category"].value_counts().to_dict()
    if ents.mandis:
        scores = scores[scores["mandi_id"].isin([m.mandi_id for m in ents.mandis])]
    if ents.states:
        scores = scores[scores["state"].isin(ents.states)]
    if ents.district:
        scores = scores[scores["district"] == ents.district]
    scores = scores.sort_values("risk_score", ascending=(ents.order == "asc")).head(limit_of(ents))

    rows = [{
        "mandi": r["mandi_name"] or r["mandi_id"],
        "state": r["state"],
        "risk_score": r2(r["risk_score"]),
        "risk_category": r["risk_category"],
        "msp_pressure_score": r2(r["msp_pressure_score"]),
        "price_volatility_score": r2(r["price_volatility_score"]),
        "arrival_anomaly_score": r2(r["arrival_anomaly_score"]),
    } for _, r in scores.iterrows()]

    res = ToolResult("risk", rows=rows, filters=ents.to_filters(), empty=not rows)
    res.facts = {
        "score_scale": "0-100 (" + ", ".join(f"{k} {v}" for k, v in config.RISK_BAND_LABELS.items()) + ")",
        "formula": "35% MSP pressure + 25% price volatility + 20% arrival variability + 20% weather variability",
        "mandis_by_category_all": {k: int(v) for k, v in category_counts.items()},
        "ranking": "lowest risk first" if ents.order == "asc" else "highest risk first",
        "shown": len(rows),
    }
    if rows:
        res.facts["first_in_ranking"] = rows[0]
    if ents.crops:
        res.notes.append("Risk scores combine all crops at each mandi (the same scores as the Risk page); "
                         "they are not calculated per crop.")
    res.chart_hint = {"type": "bar", "x": "mandi", "y": ["risk_score"], "unit": "score"}
    return res
