"""Turnover / market value tool: ranks mandis by ESTIMATED market value.

Uses the existing `market_value` table built by the data pipeline (src/feature_engineering.build_market_value,
"Rule A": arrival quantity x average modal price recorded at that mandi for that crop on that day). The same
table feeds the dashboard's "Est. Market Value" KPI, so the assistant and the dashboard always agree.
Only arrivals that have a same-day price can be valued; the coverage percentage is reported with every answer.
"""

from __future__ import annotations

from agent.catalog import get_catalog
from agent.entities import Entities
from agent.tools.base import ToolResult, limit_of, period_text, query, r2, unknown_mandi_result, where

MV = "market_value"


def turnover_ranking(ents: Entities) -> ToolResult:
    if ents.unknown_mandi:
        return unknown_mandi_result("turnover", ents)
    cat = get_catalog()
    w, p = where(ents, crop_col="crop", mandi_col="mandi_id", state_col="state",
                 date_col="arrival_date", district_col="district")
    order = "ASC" if ents.order == "asc" else "DESC"
    rows = query(
        f"SELECT mandi_name AS mandi, district, state, "
        f"ROUND(SUM(estimated_market_value), 2) AS estimated_turnover_rs, "
        f"ROUND(SUM(quantity_quintal), 2) AS total_arrivals_quintal, "
        f"ROUND(100.0 * SUM(CASE WHEN modal_price IS NOT NULL THEN quantity_quintal ELSE 0 END) "
        f"      / NULLIF(SUM(quantity_quintal), 0), 2) AS valued_quantity_pct "
        f"FROM {MV} WHERE {w} AND mandi_name IS NOT NULL GROUP BY mandi_id, mandi_name, district, state "
        f"HAVING SUM(estimated_market_value) IS NOT NULL "
        f"ORDER BY estimated_turnover_rs {order} LIMIT ?", p + [limit_of(ents)])
    total = query(
        f"SELECT ROUND(SUM(estimated_market_value), 2) v, ROUND(SUM(quantity_quintal), 2) q, "
        f"ROUND(100.0 * SUM(CASE WHEN modal_price IS NOT NULL THEN quantity_quintal ELSE 0 END) "
        f"      / NULLIF(SUM(quantity_quintal), 0), 2) c, COUNT(DISTINCT mandi_id) m, "
        f"MIN(date(arrival_date)) d1, MAX(date(arrival_date)) d2 FROM {MV} WHERE {w}", p)[0]
    res = ToolResult("turnover", rows=rows, filters=ents.to_filters(), empty=not rows)
    res.facts = {
        "period": period_text(ents, cat.date_min, cat.date_max),
        "first_record_date": total["d1"], "last_record_date": total["d2"],
        "total_estimated_market_value_rs": total["v"],
        "total_arrivals_quintal": total["q"],
        "valued_quantity_pct": total["c"],
        "mandis_matching": total["m"],
        "ranking": "lowest first" if order == "ASC" else "highest first",
        "shown": len(rows),
        "method": "arrival quantity x average modal price recorded that day (estimate, not reported sales)",
    }
    if rows:
        res.facts["first_in_ranking"] = rows[0]
    if len(rows) >= 2:
        a, b = rows[0]["estimated_turnover_rs"], rows[1]["estimated_turnover_rs"]
        res.facts["gap_first_to_second_rs"] = r2(abs(a - b))
        if b:
            res.facts["gap_first_to_second_pct"] = r2(abs(a / b - 1) * 100)
    res.notes.append(
        f"Turnover is an estimate (quantity × recorded modal price); {r2(total['c'])}% of the arrival quantity "
        "had a same-day price and could be valued.")
    res.chart_hint = {"type": "bar", "x": "mandi", "y": ["estimated_turnover_rs"], "unit": "₹"}
    return res
