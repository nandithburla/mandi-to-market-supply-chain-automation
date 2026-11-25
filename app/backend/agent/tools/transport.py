"""Transport tool: transit times by destination warehouse, filterable by mandi, state or warehouse."""

from __future__ import annotations

from agent.entities import Entities
from agent.tools.base import ToolResult, limit_of, query, r2, unknown_mandi_result, where

FROM = "transport_clean t LEFT JOIN mandis m ON t.mandi_id = m.mandi_id"


def transport_delays(ents: Entities) -> ToolResult:
    if ents.unknown_mandi:
        return unknown_mandi_result("transport", ents)
    w, p = where(ents, crop_col=None, mandi_col="t.mandi_id", state_col="m.state",
                 date_col="t.departure_dt", district_col="m.district")
    if ents.warehouse:
        w += " AND t.destination_warehouse = ?"
        p = p + [ents.warehouse]
    order = "ASC" if ents.order == "asc" else "DESC"
    valid = "t.transit_time_invalid = 0 AND t.transit_hours_clean IS NOT NULL"
    rows = query(
        f"SELECT t.destination_warehouse AS warehouse, ROUND(AVG(t.transit_hours_clean), 2) AS average_transit_hours, "
        f"COUNT(*) AS total_trips, ROUND(AVG(t.distance_km), 2) AS average_distance_km "
        f"FROM {FROM} WHERE {w} AND {valid} GROUP BY t.destination_warehouse "
        f"ORDER BY average_transit_hours {order} LIMIT ?", p + [limit_of(ents)])
    o = query(f"SELECT COUNT(*) n, SUM(t.transit_time_invalid) bad, "
              f"ROUND(AVG(CASE WHEN {valid} THEN t.transit_hours_clean END), 2) h FROM {FROM} WHERE {w}", p)[0]
    res = ToolResult("transport", rows=rows, filters=ents.to_filters(), empty=not rows)
    res.facts = {
        "overall_average_transit_hours": o["h"],
        "trips_matching": o["n"],
        "trips_with_invalid_times_excluded": o["bad"],
        "ranking": "fastest first" if order == "ASC" else "slowest first",
    }
    if rows:
        res.facts["first_in_ranking"] = rows[0]
        if len(rows) > 1:
            res.facts["last_in_ranking"] = rows[-1]
    if o["bad"]:
        res.notes.append(f"{o['bad']} trips had impossible (negative or missing) times in the raw data and are excluded.")
    res.chart_hint = {"type": "bar", "x": "warehouse", "y": ["average_transit_hours"], "unit": "hours"}
    return res
