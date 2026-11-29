"""Arrival tools: rankings, state/crop comparisons and monthly trends (+ optional forecast)."""

from __future__ import annotations

import pandas as pd

from agent.catalog import get_catalog
from agent.entities import Entities
from agent.tools.base import (ToolResult, limit_of, period_text, query, query_df, r2,
                              unknown_mandi_result, where)

AF = "arrivals_features"   # same analytics table the dashboard uses


def arrivals_ranking(ents: Entities) -> ToolResult:
    if ents.unknown_mandi:
        return unknown_mandi_result("arrivals", ents)
    cat = get_catalog()
    w, p = where(ents, crop_col="crop", mandi_col="mandi_id", state_col="state",
                 date_col="arrival_date", district_col="district")
    order = "ASC" if ents.order == "asc" else "DESC"
    group_crop = bool(ents.mandis) and not ents.crop
    sel = "mandi_name AS mandi, state, district, crop" if group_crop else "mandi_name AS mandi, state, district"
    grp = "mandi_name, state, district, crop" if group_crop else "mandi_name, state, district"
    rows = query(
        f"SELECT {sel}, ROUND(SUM(quantity_quintal), 2) AS total_arrivals_quintal, COUNT(*) AS records "
        f"FROM {AF} WHERE {w} AND mandi_name IS NOT NULL GROUP BY {grp} "
        f"ORDER BY total_arrivals_quintal {order} LIMIT ?", p + [limit_of(ents)])
    if not group_crop:
        label = ", ".join(ents.crops) if ents.crops else "All crops"
        for r in rows:
            r["crop"] = label
    total = query(f"SELECT ROUND(SUM(quantity_quintal), 2) t, COUNT(DISTINCT mandi_id) m, COUNT(*) n "
                  f"FROM {AF} WHERE {w}", p)[0]
    res = ToolResult("arrivals", rows=rows, filters=ents.to_filters(), empty=not rows)
    res.facts = {
        "period": period_text(ents, cat.date_min, cat.date_max),
        "total_arrivals_quintal_all_matching": total["t"],
        "mandis_matching": total["m"],
        "records_matching": total["n"],
        "ranking": "lowest first" if order == "ASC" else "highest first",
        "shown": len(rows),
    }
    if rows:
        res.facts["first_in_ranking"] = rows[0]
    if len(rows) >= 2:
        # computed here from the database rows, so an explanation can quote it instead of calculating
        a, b = rows[0]["total_arrivals_quintal"], rows[1]["total_arrivals_quintal"]
        res.facts["gap_first_to_second_quintal"] = r2(abs(a - b))
        if b:
            res.facts["gap_first_to_second_pct"] = r2(abs(a / b - 1) * 100)
    res.chart_hint = {"type": "bar", "x": "mandi", "y": ["total_arrivals_quintal"], "unit": "qtl"}
    return res


def arrivals_comparison(ents: Entities) -> ToolResult:
    cat = get_catalog()
    by_mandi = len(ents.mandis) >= 2                      # "compare wheat arrivals in A and B"
    by_crop = not by_mandi and len(ents.crops) >= 2 and len(ents.states) < 2
    key = "mandi" if by_mandi else ("crop" if by_crop else "state")
    col = "mandi_name" if by_mandi else key
    w, p = where(ents, crop_col="crop", mandi_col="mandi_id", state_col="state", date_col="arrival_date")
    rows = query(
        f"SELECT {col} AS {key}, ROUND(SUM(quantity_quintal), 2) AS total_arrivals_quintal, COUNT(*) AS records, "
        f"COUNT(DISTINCT mandi_id) AS mandis, ROUND(AVG(quantity_quintal), 2) AS average_per_arrival_quintal "
        f"FROM {AF} WHERE {w} AND {col} IS NOT NULL GROUP BY {col} ORDER BY total_arrivals_quintal DESC", p)
    res = ToolResult("arrivals_comparison", rows=rows, filters=ents.to_filters(), empty=not rows)
    res.facts = {"period": period_text(ents, cat.date_min, cat.date_max), "compared_by": key,
                 "groups": len(rows)}
    if len(rows) >= 2:
        top, second = rows[0], rows[1]
        res.facts["leader"] = top[key]
        res.facts["leader_total_quintal"] = top["total_arrivals_quintal"]
        res.facts["runner_up"] = second[key]
        res.facts["runner_up_total_quintal"] = second["total_arrivals_quintal"]
        res.facts["difference_quintal"] = r2(top["total_arrivals_quintal"] - second["total_arrivals_quintal"])
        if second["total_arrivals_quintal"]:
            res.facts["leader_ahead_by_pct"] = r2(
                (top["total_arrivals_quintal"] / second["total_arrivals_quintal"] - 1) * 100)
    if key == "state" and query(f"SELECT COUNT(*) c FROM {AF} WHERE state IS NULL")[0]["c"]:
        res.notes.append("Some mandis have no state recorded in the data and are not included in state totals.")
    res.chart_hint = {"type": "bar", "x": key, "y": ["total_arrivals_quintal"], "unit": "qtl"}
    return res


def arrivals_trend(ents: Entities) -> ToolResult:
    if ents.unknown_mandi:
        return unknown_mandi_result("arrivals_trend", ents)
    cat = get_catalog()
    w, p = where(ents, crop_col="crop", mandi_col="mandi_id", state_col="state",
                 date_col="arrival_date", district_col="district")
    rows = query(
        f"SELECT strftime('%Y-%m', arrival_date) AS month, ROUND(SUM(quantity_quintal), 2) AS total_arrivals_quintal, "
        f"COUNT(*) AS records FROM {AF} WHERE {w} GROUP BY month ORDER BY month", p)
    res = ToolResult("arrivals_trend", rows=rows, filters=ents.to_filters(), empty=not rows)
    if not rows:
        return res
    first, last = rows[0], rows[-1]
    peak = max(rows, key=lambda r: r["total_arrivals_quintal"])
    low = min(rows, key=lambda r: r["total_arrivals_quintal"])
    res.facts = {
        "period": period_text(ents, cat.date_min, cat.date_max),
        "first_month": first["month"], "first_month_total_quintal": first["total_arrivals_quintal"],
        "last_month": last["month"], "last_month_total_quintal": last["total_arrivals_quintal"],
        "peak_month": peak["month"], "peak_month_total_quintal": peak["total_arrivals_quintal"],
        "lowest_month": low["month"], "lowest_month_total_quintal": low["total_arrivals_quintal"],
    }
    if first["total_arrivals_quintal"]:
        res.facts["change_first_to_last_pct"] = r2(
            (last["total_arrivals_quintal"] / first["total_arrivals_quintal"] - 1) * 100)
    if last["month"] == cat.date_max.strftime("%Y-%m") and cat.date_max.day < 28:
        res.notes.append(f"The last month ({last['month']}) only has data up to {cat.date_max.isoformat()}, "
                         "so its total is partial.")
    if ents.forecast:
        _add_arrivals_forecast(res, ents, w, p)
    res.chart_hint = {"type": "line", "x": "month", "y": ["total_arrivals_quintal"], "unit": "qtl"}
    return res


def _add_arrivals_forecast(res: ToolResult, ents: Entities, w: str, p: list) -> None:
    from src import analytics

    df = query_df(f"SELECT arrival_date, crop, mandi_id, quantity_quintal FROM {AF} WHERE {w}", p)
    if df.empty:
        return
    df["arrival_date"] = pd.to_datetime(df["arrival_date"])
    fc = analytics.forecast_arrivals(df, periods=14)
    future = fc[fc["is_forecast"]]
    res.facts["forecast_method"] = "Holt exponential smoothing (same model as the dashboard)"
    res.facts["forecast_next_14_days_total_quintal"] = r2(future["forecast"].sum())
    res.facts["forecast_daily_average_quintal"] = r2(future["forecast"].mean())
    res.facts["forecast_until"] = future["date"].max().date().isoformat()
    res.notes.append("The forecast is a statistical projection from past data, not a guarantee.")
