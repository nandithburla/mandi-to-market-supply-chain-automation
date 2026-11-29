"""Price tools: price vs MSP rankings, monthly price trends (+ forecast) and a data-based selling view."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd

from agent.catalog import get_catalog
from agent.entities import Entities
from agent.tools.base import (ToolResult, limit_of, period_text, query, query_df, r2,
                              unknown_mandi_result, where)

FROM = "price_features pf LEFT JOIN mandis m ON pf.mandi_id = m.mandi_id"


def _where(ents: Entities):
    return where(ents, crop_col="pf.crop", mandi_col="pf.mandi_id", state_col="m.state",
                 date_col="pf.price_date", district_col="pf.district")


# Each crop has exactly one MSP (verified by tests/test_data_integrity.py), so the gap is
# simply average price minus MSP. This keeps "price", "MSP" and "gap" consistent in every answer.
GAP = "ROUND(AVG(pf.modal_price) - AVG(pf.msp_per_quintal), 2)"


def _overall(w: str, p: list) -> dict:
    return query(
        f"SELECT COUNT(*) AS records, ROUND(AVG(pf.modal_price), 2) AS average_price, "
        f"ROUND(AVG(pf.msp_per_quintal), 2) AS average_msp, {GAP} AS average_gap, "
        f"SUM(pf.below_msp) AS below_msp_count, COUNT(pf.msp_per_quintal) AS records_with_msp, "
        f"COUNT(DISTINCT pf.crop) AS crops FROM {FROM} WHERE {w}", p)[0]


def price_vs_msp(ents: Entities) -> ToolResult:
    if ents.unknown_mandi:
        return unknown_mandi_result("prices", ents)
    cat = get_catalog()
    w, p = _where(ents)
    by_crop_only = len(ents.crops) >= 2 and not ents.mandis
    group = "pf.crop" if by_crop_only else "m.mandi_name, pf.crop"
    mandi_sel = "'All mandis'" if by_crop_only else "m.mandi_name"
    having, order_by, basis = "", "average_gap ASC", "most below MSP first"
    if ents.below_msp:
        having, basis = "HAVING average_gap < 0", "only groups whose average price is below MSP, furthest below first"
    elif ents.above_msp:
        having, order_by, basis = "HAVING average_gap > 0", "average_gap DESC", "only groups above MSP, furthest above first"
    elif ents.price_level_focus and ents.order:
        order_by = f"average_price {'ASC' if ents.order == 'asc' else 'DESC'}"
        basis = "lowest average price first" if ents.order == "asc" else "highest average price first"
    elif ents.order == "desc" and ents.msp_focus:
        order_by, basis = "average_gap DESC", "furthest above MSP first"
    rows = query(
        f"SELECT {mandi_sel} AS mandi, pf.crop AS crop, ROUND(AVG(pf.modal_price), 2) AS average_price, "
        f"ROUND(AVG(pf.msp_per_quintal), 2) AS average_msp, {GAP} AS average_gap, "
        f"SUM(pf.below_msp) AS below_msp_count, COUNT(*) AS total_records, "
        f"COUNT(pf.msp_per_quintal) AS records_with_msp, "   # base of pct_below_msp (records without MSP excluded)
        f"ROUND(100.0 * SUM(pf.below_msp) / NULLIF(COUNT(pf.msp_per_quintal), 0), 2) AS pct_below_msp "
        f"FROM {FROM} WHERE {w} {'' if by_crop_only else 'AND m.mandi_name IS NOT NULL'} "
        f"GROUP BY {group} {having} ORDER BY {order_by} LIMIT ?", p + [limit_of(ents)])
    o = _overall(w, p)
    res = ToolResult("prices", rows=rows, filters=ents.to_filters(), empty=not rows)
    res.facts = {
        "period": period_text(ents, cat.date_min, cat.date_max),
        "ranking_basis": basis,
        "overall_records": o["records"],
        "overall_pct_below_msp": r2(100 * o["below_msp_count"] / o["records_with_msp"]) if o["records_with_msp"] else None,
        "shown": len(rows),
    }
    if o["crops"] == 1:   # an average price across different crops would be meaningless
        res.facts.update({"overall_average_price": o["average_price"], "overall_average_msp": o["average_msp"],
                          "overall_average_gap": o["average_gap"]})
    if rows:
        res.facts["first_in_ranking"] = rows[0]
    if o["records"] and o["records_with_msp"] < o["records"]:
        res.notes.append(f"{o['records'] - o['records_with_msp']} of {o['records']} price records have no MSP value "
                         "and are left out of MSP comparisons.")
    res.chart_hint = {"type": "bar", "x": "mandi", "y": ["average_price", "average_msp"], "unit": "₹/qtl"}
    return res


def _monthly(w: str, p: list) -> list[dict]:
    return query(
        f"SELECT strftime('%Y-%m', pf.price_date) AS month, ROUND(AVG(pf.modal_price), 2) AS average_price, "
        f"ROUND(AVG(pf.msp_per_quintal), 2) AS average_msp, "
        f"ROUND(100.0 * SUM(pf.below_msp) / NULLIF(COUNT(pf.msp_per_quintal), 0), 2) AS pct_below_msp, "
        f"COUNT(*) AS records FROM {FROM} WHERE {w} GROUP BY month ORDER BY month", p)


def _forecast(res: ToolResult, w: str, p: list) -> None:
    from src import analytics

    df = query_df(f"SELECT pf.price_date, pf.modal_price FROM {FROM} WHERE {w}", p)
    if df.empty:
        return
    df["price_date"] = pd.to_datetime(df["price_date"])
    daily = df.groupby("price_date")["modal_price"].mean().sort_index()
    # A day without price records is "no observation", not a price of zero: carry the last price
    # forward before forecasting (the shared helper fills gaps with 0, which suits arrivals only).
    daily = daily.reindex(pd.date_range(daily.index.min(), daily.index.max(), freq="D")).ffill()
    fc = analytics.forecast_series(daily, periods=14)
    future = fc[fc["is_forecast"]]
    res.facts["forecast_method"] = "Holt exponential smoothing on daily average prices"
    res.facts["forecast_next_14_days_average_price"] = r2(future["forecast"].mean())
    res.facts["forecast_until"] = future["date"].max().date().isoformat()
    res.facts["last_14_days_average_price"] = r2(daily.tail(14).mean())
    res.notes.append("The forecast is a statistical projection from past prices, not a guarantee.")


def price_trend(ents: Entities) -> ToolResult:
    if ents.unknown_mandi:
        return unknown_mandi_result("price_trend", ents)
    cat = get_catalog()
    w, p = _where(ents)
    res = ToolResult("price_trend", filters=ents.to_filters())
    res.facts["period"] = period_text(ents, cat.date_min, cat.date_max)

    if ents.crop:
        rows = _monthly(w, p)
        res.rows, res.empty = rows, not rows
        if not rows:
            return res
        first, last = rows[0], rows[-1]
        peak = max(rows, key=lambda r: r["average_price"])
        low = min(rows, key=lambda r: r["average_price"])
        res.facts.update({
            "crop": ents.crop,
            "first_month": first["month"], "first_month_average_price": first["average_price"],
            "last_month": last["month"], "last_month_average_price": last["average_price"],
            "change_first_to_last_pct": r2((last["average_price"] / first["average_price"] - 1) * 100)
            if first["average_price"] else None,
            "highest_month": peak["month"], "highest_month_average_price": peak["average_price"],
            "lowest_month": low["month"], "lowest_month_average_price": low["average_price"],
            "msp": last["average_msp"],
        })
        if last["average_msp"]:
            res.facts["last_month_gap_to_msp"] = r2(last["average_price"] - last["average_msp"])
        if ents.forecast:
            _forecast(res, w, p)
        res.chart_hint = {"type": "line", "x": "month", "y": ["average_price", "average_msp"], "unit": "₹/qtl"}
        return res

    # no single crop: one summary row per crop (mixing crops in one average would be meaningless)
    crops = ents.crops or list(cat.crops)
    rows = []
    for crop in crops:
        sub = Entities(**{**ents.__dict__, "crops": [crop]})
        cw, cp = _where(sub)
        months = _monthly(cw, cp)
        if not months:
            continue
        f, l = months[0], months[-1]
        rows.append({"crop": crop, "first_month": f["month"], "first_month_average_price": f["average_price"],
                     "last_month": l["month"], "last_month_average_price": l["average_price"],
                     "change_pct": r2((l["average_price"] / f["average_price"] - 1) * 100) if f["average_price"] else None,
                     "msp": l["average_msp"]})
    rows.sort(key=lambda r: (r["change_pct"] is None, -(r["change_pct"] or 0)))
    res.rows, res.empty = rows, not rows
    res.facts["crops_compared"] = len(rows)
    if rows:
        res.facts["largest_rise"] = rows[0]
        res.facts["largest_fall_or_smallest_rise"] = rows[-1]
    res.chart_hint = {"type": "bar", "x": "crop", "y": ["change_pct"], "unit": "%"}
    return res


def sell_advice(ents: Entities) -> ToolResult:
    """Data-based view for 'should I sell now or wait?' - facts only, never a guarantee."""
    if ents.unknown_mandi:
        return unknown_mandi_result("sell_advice", ents)
    cat = get_catalog()
    res = ToolResult("sell_advice", filters=ents.to_filters())
    if not ents.crop:
        res.empty = True
        res.facts = {"needs_crop": True, "crops_available": list(cat.crops)}
        return res
    recent = Entities(**{**ents.__dict__, "date_from": cat.date_max - timedelta(days=29), "date_to": cat.date_max})
    w30, p30 = _where(recent)
    o = _overall(w30, p30)
    wall, pall = _where(Entities(**{**ents.__dict__, "date_from": None, "date_to": None}))
    months = _monthly(wall, pall)
    if not o["records"] or not months:
        res.empty = True
        return res
    last3 = months[-3:]
    res.rows = months
    res.facts = {
        "crop": ents.crop,
        "recent_window": f"last 30 days of data ({(cat.date_max - timedelta(days=29)).isoformat()} to {cat.date_max.isoformat()})",
        "recent_average_price": o["average_price"],
        "msp": o["average_msp"],
        "recent_gap_to_msp": o["average_gap"],
        "recent_pct_records_below_msp": r2(100 * o["below_msp_count"] / o["records_with_msp"]) if o["records_with_msp"] else None,
        "three_month_window": f"{last3[0]['month']} to {last3[-1]['month']}",
        "three_month_change_pct": r2((last3[-1]["average_price"] / last3[0]["average_price"] - 1) * 100)
        if last3[0]["average_price"] else None,
    }
    _forecast(res, wall, pall)
    fa, ra = res.facts.get("forecast_next_14_days_average_price"), res.facts.get("recent_average_price")
    if fa is not None and ra:
        res.facts["forecast_vs_recent_pct"] = r2((fa / ra - 1) * 100)
    res.notes.append("This is a data summary to support your decision, not financial advice. Local conditions, "
                     "storage costs and quality also matter.")
    res.chart_hint = {"type": "line", "x": "month", "y": ["average_price", "average_msp"], "unit": "₹/qtl"}
    return res
