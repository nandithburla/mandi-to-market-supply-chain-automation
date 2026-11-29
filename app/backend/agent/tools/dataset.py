"""Questions about the database itself: date coverage ("latest date?") and the list of crops."""

from __future__ import annotations

from agent.catalog import get_catalog
from agent.entities import Entities, fmt_date
from agent.tools.base import ToolResult, query, r2

# (dataset label, table, date expression) - read live, never hard-coded
_DATASETS = [
    ("Arrivals", "arrivals_features", "date(arrival_date)"),
    ("Prices and MSP", "price_features", "date(price_date)"),
    ("Weather sensors", "weather_clean", "date(substr(timestamp_ist, 1, 10))"),
    ("Transport trips", "transport_clean", "date(departure_dt)"),
]


def data_coverage(ents: Entities) -> ToolResult:
    cat = get_catalog()
    rows = []
    for label, table, expr in _DATASETS:
        r = query(f"SELECT MIN({expr}) AS first_date, MAX({expr}) AS last_date, COUNT(*) AS records FROM {table}")[0]
        rows.append({"dataset": label, "first_date": r["first_date"], "last_date": r["last_date"],
                     "records": r["records"]})
    res = ToolResult("data_coverage", rows=rows, filters=ents.to_filters(), empty=False)
    res.facts = {"date_from": cat.date_min.isoformat(), "date_to": cat.date_max.isoformat(),
                 "latest_date": cat.date_max.isoformat(), "mandis": len(cat.mandis), "crops": list(cat.crops)}
    res.notes.append("“Latest” means the most recent date in this database, not today's live market.")
    return res


def crop_list(ents: Entities) -> ToolResult:
    """Which crops exist in the data, with how much of each was traded (real database figures)."""
    cat = get_catalog()
    arr = {r["crop"]: r for r in query(
        "SELECT crop, ROUND(SUM(quantity_quintal), 2) AS total_arrivals_quintal, COUNT(DISTINCT mandi_id) AS mandis "
        "FROM arrivals_features WHERE crop IS NOT NULL GROUP BY crop")}
    prices = {r["crop"]: r for r in query(
        "SELECT crop, ROUND(AVG(modal_price), 2) AS average_price, ROUND(AVG(msp_per_quintal), 2) AS msp "
        "FROM price_features WHERE crop IS NOT NULL GROUP BY crop")}
    rows = []
    for crop in cat.crops:
        a, pr = arr.get(crop, {}), prices.get(crop, {})
        rows.append({"crop": crop, "total_arrivals_quintal": a.get("total_arrivals_quintal"),
                     "mandis": a.get("mandis"), "average_price": pr.get("average_price"),
                     "msp": pr.get("msp")})
    rows.sort(key=lambda r: r["total_arrivals_quintal"] or 0, reverse=True)
    res = ToolResult("crop_list", rows=rows, filters=ents.to_filters(), empty=not rows)
    res.facts = {"crop_count": len(rows), "crops": [r["crop"] for r in rows],
                 "period": f"{fmt_date(cat.date_min)} – {fmt_date(cat.date_max)}",
                 "largest_by_arrivals": rows[0]["crop"] if rows else None,
                 "largest_total_arrivals_quintal": r2(rows[0]["total_arrivals_quintal"]) if rows else None}
    res.chart_hint = {"type": "bar", "x": "crop", "y": ["total_arrivals_quintal"], "unit": "qtl"}
    return res
