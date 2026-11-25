"""Mandi profile and help/scope tools."""

from __future__ import annotations

from agent.catalog import get_catalog
from agent.entities import Entities
from agent.tools.base import ToolResult, query, r2, unknown_mandi_result


def mandi_profile(ents: Entities) -> ToolResult:
    if ents.unknown_mandi or not ents.mandis:
        if ents.unknown_mandi:
            return unknown_mandi_result("mandi_profile", ents)
        return dataset_help(ents)
    m = ents.mandis[0]
    rows = query(
        "SELECT crop, ROUND(SUM(quantity_quintal), 2) AS total_arrivals_quintal, COUNT(*) AS records "
        "FROM arrivals_features WHERE mandi_id = ? GROUP BY crop ORDER BY total_arrivals_quintal DESC", [m.mandi_id])
    prices = {r["crop"]: r for r in query(
        "SELECT crop, ROUND(AVG(modal_price), 2) AS average_price, ROUND(AVG(msp_per_quintal), 2) AS average_msp "
        "FROM price_features WHERE mandi_id = ? GROUP BY crop", [m.mandi_id])}
    for r in rows:
        r["average_price"] = prices.get(r["crop"], {}).get("average_price")
        r["average_msp"] = prices.get(r["crop"], {}).get("average_msp")
    pr = query("SELECT COUNT(*) n, SUM(below_msp) b, COUNT(msp_per_quintal) k FROM price_features WHERE mandi_id = ?",
               [m.mandi_id])[0]
    tr = query("SELECT COUNT(*) n, ROUND(AVG(CASE WHEN transit_time_invalid = 0 THEN transit_hours_clean END), 2) h "
               "FROM transport_clean WHERE mandi_id = ?", [m.mandi_id])[0]
    area = query("SELECT total_area_acres FROM mandis WHERE mandi_id = ?", [m.mandi_id])[0]["total_area_acres"]

    from agent.tools.risk import risk_ranking
    risk = risk_ranking(Entities(mandis=[m], top_n=1)).rows

    res = ToolResult("mandi_profile", rows=rows, filters=ents.to_filters(), empty=False)
    res.facts = {
        "mandi": m.name, "mandi_id": m.mandi_id, "district": m.district, "state": m.state or "not recorded",
        "mandi_type": m.mandi_type, "area_acres": r2(area),
        "total_arrivals_quintal": r2(sum(r["total_arrivals_quintal"] or 0 for r in rows)),
        "crops_traded": len(rows),
        "top_crop": rows[0]["crop"] if rows else None,
        "price_records": pr["n"],
        "pct_price_records_below_msp": r2(100 * pr["b"] / pr["k"]) if pr["k"] else None,
        "transport_trips": tr["n"], "average_transit_hours": tr["h"],
    }
    if risk:
        res.facts["risk_score"] = risk[0]["risk_score"]
        res.facts["risk_category"] = risk[0]["risk_category"]
    if len(ents.mandis) > 1:
        res.notes.append("Other mandis with a similar name: " + ", ".join(x.name for x in ents.mandis[1:]) + ".")
    res.chart_hint = {"type": "bar", "x": "crop", "y": ["total_arrivals_quintal"], "unit": "qtl"}
    return res


def dataset_help(ents: Entities) -> ToolResult:
    cat = get_catalog()
    res = ToolResult("help", filters=ents.to_filters(), empty=False)
    res.facts = {
        "crops": list(cat.crops),
        "mandis": len(cat.mandis),
        "states": list(cat.states),
        "warehouses": list(cat.warehouses),
        "date_from": cat.date_min.isoformat(),
        "date_to": cat.date_max.isoformat(),
        "example_questions": [
            "Which mandis had the highest wheat arrivals in Punjab in June?",
            "Which mandis sold mustard below MSP?",
            "How did maize prices change month by month? Forecast the next two weeks.",
            "Which mandis have the highest risk?",
            "Does rainfall affect arrivals?",
            "Which warehouse has the longest transit time?",
            "Tell me about Jaipur Mandi.",
            "Should I sell my wheat now or wait?",
        ],
    }
    if ents.unknown_mandi:
        res.facts["unknown_mandi"] = ents.unknown_mandi
        res.facts["suggestions"] = ents.mandi_suggestions
    return res
