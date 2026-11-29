"""Deterministic, database-only answers. Used when the LLM is off, fails, or is rejected by grounding."""

from __future__ import annotations

from agent.tools.base import ToolResult


def n(x, nd: int = 2) -> str:
    """Format a number with thousands separators; '—' for missing."""
    if x is None:
        return "—"
    if isinstance(x, int) or float(x).is_integer():
        return f"{int(round(float(x))):,}"
    return f"{float(x):,.{nd}f}"


def rs(x) -> str:
    return "—" if x is None else f"₹{n(x)}"


def _scope(res: ToolResult) -> str:
    f = res.filters
    bits = []
    if f.get("crops"):
        bits.append(", ".join(f["crops"]))
    if f.get("mandis"):
        bits.append("at " + ", ".join(f["mandis"]))
    if f.get("states"):
        bits.append("in " + " and ".join(f["states"]))
    if f.get("district"):
        bits.append(f"in {f['district']} district")
    if f.get("warehouse"):
        bits.append(f"to {f['warehouse']}")
    return " ".join(bits)


def _with_notes(text: str, res: ToolResult) -> str:
    if res.notes:
        text += "\n\nNote: " + " ".join(res.notes)
    return text


def _unknown_mandi(res: ToolResult) -> str:
    name = res.facts.get("unknown_mandi")
    sugg = res.facts.get("suggestions") or []
    msg = f"I could not find a mandi called \"{name}\" in the database, so I have not answered about other mandis instead."
    if sugg:
        msg += " Did you mean: " + ", ".join(sugg) + "?"
    return msg


def _no_data(res: ToolResult) -> str:
    scope = _scope(res)
    period = res.filters.get("period", {}).get("label")
    return ("I could not find matching records" + (f" for {scope}" if scope else "")
            + (f" in {period}" if period else "") + ". Try a different crop, mandi, state or time period.")


def render(res: ToolResult) -> str:
    f = res.facts
    if f.get("unknown_mandi") and res.empty:
        return _unknown_mandi(res)
    if res.intent == "sell_advice" and f.get("needs_crop"):
        return "Which crop are you thinking of selling? I have data for: " + ", ".join(f["crops_available"]) + "."
    if res.empty:
        return _no_data(res)
    fn = _RENDERERS.get(res.intent, _render_help)
    return _with_notes(fn(res), res)


def _location(r: dict) -> str:
    parts = [x for x in (r.get("district"), r.get("state")) if x and x != "Unknown District"]
    return ", ".join(parts) if parts else "location not recorded"


def _render_arrivals(res: ToolResult) -> str:
    f, scope = res.facts, _scope(res)
    first = res.rows[0]
    word = "lowest" if f["ranking"] == "lowest first" else "highest"
    crop_words = (", ".join(res.filters["crops"]) + " ") if res.filters.get("crops") else ""
    where_words = (" " + " ".join(b for b in [("in " + " and ".join(res.filters["states"])) if res.filters.get("states") else "",
                                               (f"in {res.filters['district']} district") if res.filters.get("district") else ""] if b))
    lines = [f"The mandi with the {word} {crop_words.lower()}arrivals{where_words.rstrip()} is {first['mandi']}.",
             f"• Total arrivals: {n(first['total_arrivals_quintal'])} quintals",
             f"• Location: {_location(first)}",
             f"• Period: {f['period']}"]
    if len(res.rows) > 1:
        lines.append(f"\nRanking ({f['ranking']}" + (f", {scope}" if scope else "") + "):")
        for i, r in enumerate(res.rows[:5], 1):
            crop = f" of {r['crop']}" if r.get("crop") and r["crop"] != "All crops" and not res.filters.get("crops") else ""
            lines.append(f"{i}. {r['mandi']} ({_location(r)}) — {n(r['total_arrivals_quintal'])} quintals{crop}")
    lines.append(f"\nAll {n(f['mandis_matching'])} matching mandis together received "
                 f"{n(f['total_arrivals_quintal_all_matching'])} quintals ({n(f['records_matching'])} records). "
                 "This is based on the available database records.")
    return "\n".join(lines)


def _render_turnover(res: ToolResult) -> str:
    f = res.facts
    first = res.rows[0]
    word = "lowest" if f["ranking"] == "lowest first" else "highest"
    scope = _scope(res)
    lines = [f"The mandi with the {word} estimated turnover" + (f" for {scope}" if scope else "")
             + f" is {first['mandi']}.",
             f"• Estimated turnover: {rs(first['estimated_turnover_rs'])}",
             f"• Arrivals behind it: {n(first['total_arrivals_quintal'])} quintals",
             f"• Location: {_location(first)}",
             f"• Period: {f['period']}"]
    if len(res.rows) > 1:
        lines.append(f"\nRanking ({f['ranking']}):")
        for i, r in enumerate(res.rows[:5], 1):
            lines.append(f"{i}. {r['mandi']} ({_location(r)}) — {rs(r['estimated_turnover_rs'])}")
    lines.append(f"\nTotal estimated market value of all {n(f['mandis_matching'])} matching mandis: "
                 f"{rs(f['total_estimated_market_value_rs'])}.")
    return "\n".join(lines)


def _render_season(res: ToolResult) -> str:
    f = res.facts
    lines = []
    gk = f.get("general_knowledge") or {}
    if gk:
        lines.append("General agricultural knowledge (north India, not from the database):")
        for s, info in gk.items():
            lines.append(f"• {s}: sown {info['sowing']}, harvested {info['harvest']}; typical crops: "
                         f"{', '.join(info['typical_crops'])}.")
    if res.rows:
        lines.append(f"\nFrom the database ({f['database_period']}):")
        for r in res.rows:
            share = (f"; {n(r['share_in_usual_harvest_months_pct'])}% of its arrivals came in the usual harvest months"
                     if r.get("share_in_usual_harvest_months_pct") is not None else "")
            lines.append(f"• {r['crop']} ({r['season_general_knowledge']}): arrivals peaked in "
                         f"{r['peak_arrival_month_in_data']} ({n(r['peak_month_arrivals_quintal'])} quintals), "
                         f"total {n(r['total_arrivals_quintal'])} quintals{share}.")
    else:
        lines.append("\nNone of these crops are in the database, so I have no arrival figures for them.")
    return "\n".join(lines)


def _render_crop_list(res: ToolResult) -> str:
    f = res.facts
    lines = [f"The database contains {n(f['crop_count'])} crops: {', '.join(f['crops'])} "
             f"(records from {f['period']})."]
    for r in res.rows:
        lines.append(f"• {r['crop']}: {n(r['total_arrivals_quintal'])} quintals of arrivals in {n(r['mandis'])} mandis"
                     + (f", average price {rs(r['average_price'])}/qtl (MSP {rs(r['msp'])})" if r.get("average_price") else ""))
    lines.append("Ask about any of them, for example “Which mandi has the highest cotton arrivals?”")
    return "\n".join(lines)


def _render_data_coverage(res: ToolResult) -> str:
    from datetime import date as _d
    from agent.entities import fmt_date
    f = res.facts
    lines = [f"Your database contains records from {fmt_date(_d.fromisoformat(f['date_from']))} to "
             f"{fmt_date(_d.fromisoformat(f['date_to']))}. The latest date available is "
             f"{fmt_date(_d.fromisoformat(f['latest_date']))}."]
    for r in res.rows:
        lines.append(f"• {r['dataset']}: {r['first_date']} to {r['last_date']} ({n(r['records'])} records)")
    return "\n".join(lines)


def _render_arrivals_comparison(res: ToolResult) -> str:
    f = res.facts
    lines = [f"Arrivals compared by {f['compared_by']}" + (f" for {_scope(res)}" if _scope(res) else "")
             + f", {f['period']}:"]
    for i, r in enumerate(res.rows, 1):
        key = r.get("mandi") or r.get("state") or r.get("crop")
        src = "" if r.get("mandi") else f" from {n(r['mandis'])} mandis"
        lines.append(f"{i}. {key} — {n(r['total_arrivals_quintal'])} quintals{src} ({n(r['records'])} records)")
    if f.get("leader_ahead_by_pct") is not None:
        lines.append(f"{f['leader']} is ahead of {f['runner_up']} by {n(f['difference_quintal'])} quintals "
                     f"({n(f['leader_ahead_by_pct'])}%).")
    return "\n".join(lines)


def _render_arrivals_trend(res: ToolResult) -> str:
    f, scope = res.facts, _scope(res)
    text = (f"Monthly arrivals" + (f" for {scope}" if scope else "") + f" ({f['period']}): "
            f"{f['first_month']} had {n(f['first_month_total_quintal'])} quintals and {f['last_month']} had "
            f"{n(f['last_month_total_quintal'])} quintals")
    if f.get("change_first_to_last_pct") is not None:
        text += f" (a change of {n(f['change_first_to_last_pct'])}%)"
    text += (f". The busiest month was {f['peak_month']} ({n(f['peak_month_total_quintal'])} quintals) and the "
             f"quietest was {f['lowest_month']} ({n(f['lowest_month_total_quintal'])} quintals).")
    if "forecast_next_14_days_total_quintal" in f:
        text += (f"\nForecast: about {n(f['forecast_next_14_days_total_quintal'])} quintals in total over the next "
                 f"14 days (≈{n(f['forecast_daily_average_quintal'])} per day, until {f['forecast_until']}).")
    return text


def _render_prices(res: ToolResult) -> str:
    f, scope = res.facts, _scope(res)
    lines = [f"Price vs MSP" + (f" for {scope}" if scope else "") + f", {f['period']} ({f['ranking_basis']}):"]
    for i, r in enumerate(res.rows[:5], 1):
        gap = r["average_gap"]
        rel = "below" if gap is not None and gap < 0 else "above"
        lines.append(f"{i}. {r['mandi']} ({r['crop']}) — avg price {rs(r['average_price'])}/qtl, MSP "
                     f"{rs(r['average_msp'])}, {rs(abs(gap) if gap is not None else None)} {rel} MSP; "
                     f"{n(r['below_msp_count'])} of {n(r['total_records'])} records below MSP")
    if f.get("overall_average_price") is not None:
        lines.append(f"Overall for this selection: average price {rs(f['overall_average_price'])}/qtl vs MSP "
                     f"{rs(f['overall_average_msp'])}; {n(f['overall_pct_below_msp'])}% of price records were below MSP.")
    else:
        lines.append(f"Across this selection, {n(f['overall_pct_below_msp'])}% of price records were below MSP.")
    return "\n".join(lines)


def _render_price_trend(res: ToolResult) -> str:
    f = res.facts
    if "crop" not in f:
        lines = [f"Price change by crop, first to last month ({f['period']}):"]
        for i, r in enumerate(res.rows, 1):
            lines.append(f"{i}. {r['crop']}: {rs(r['first_month_average_price'])} ({r['first_month']}) → "
                         f"{rs(r['last_month_average_price'])} ({r['last_month']}), {n(r['change_pct'])}%")
        return "\n".join(lines)
    scope = _scope(res)
    text = (f"{scope or f['crop']} prices ({f['period']}): average {rs(f['first_month_average_price'])}/qtl in "
            f"{f['first_month']} and {rs(f['last_month_average_price'])}/qtl in {f['last_month']}")
    if f.get("change_first_to_last_pct") is not None:
        text += f" ({n(f['change_first_to_last_pct'])}%)"
    text += (f". Highest month: {f['highest_month']} ({rs(f['highest_month_average_price'])}); lowest: "
             f"{f['lowest_month']} ({rs(f['lowest_month_average_price'])}).")
    if f.get("msp") is not None and f.get("last_month_gap_to_msp") is not None:
        rel = "above" if f["last_month_gap_to_msp"] >= 0 else "below"
        text += f" In {f['last_month']} the average was {rs(abs(f['last_month_gap_to_msp']))} {rel} the MSP of {rs(f['msp'])}."
    if "forecast_next_14_days_average_price" in f:
        text += (f"\nForecast: an average of about {rs(f['forecast_next_14_days_average_price'])}/qtl over the next "
                 f"14 days (until {f['forecast_until']}).")
    return text


def _render_sell_advice(res: ToolResult) -> str:
    f = res.facts
    gap = f.get("recent_gap_to_msp")
    rel = "above" if gap is not None and gap >= 0 else "below"
    text = (f"{f['crop']} — {f['recent_window']}: average price {rs(f['recent_average_price'])}/qtl, "
            f"{rs(abs(gap) if gap is not None else None)} {rel} the MSP of {rs(f['msp'])}; "
            f"{n(f['recent_pct_records_below_msp'])}% of recent price records were below MSP.")
    if f.get("three_month_change_pct") is not None:
        text += f" Over {f['three_month_window']} the monthly average changed by {n(f['three_month_change_pct'])}%."
    if f.get("forecast_next_14_days_average_price") is not None:
        text += (f" The 14-day forecast averages {rs(f['forecast_next_14_days_average_price'])}/qtl"
                 + (f" ({n(f['forecast_vs_recent_pct'])}% versus the recent average)." if f.get("forecast_vs_recent_pct") is not None else "."))
    return text


def _render_risk(res: ToolResult) -> str:
    f = res.facts
    lines = [f"Mandi risk scores ({f['ranking']}; scale {f['score_scale']}):"]
    for i, r in enumerate(res.rows[:5], 1):
        state = f", {r['state']}" if r.get("state") else ""
        lines.append(f"{i}. {r['mandi']}{state} — {n(r['risk_score'])} ({r['risk_category']}); MSP pressure "
                     f"{n(r['msp_pressure_score'])}, price volatility {n(r['price_volatility_score'])}, arrival "
                     f"variability {n(r['arrival_anomaly_score'])}")
    counts = f.get("mandis_by_category_all") or {}
    if counts:
        lines.append("All mandis by category: " + ", ".join(f"{k} {n(v)}" for k, v in sorted(counts.items())) + ".")
    lines.append(f"Score = {f['formula']}.")
    return "\n".join(lines)


def _render_weather(res: ToolResult) -> str:
    f = res.facts
    text = (f"Weather for {f['period']}: average temperature {n(f['average_temperature_c'])}°C, average rainfall "
            f"{n(f['average_rainfall_mm_per_reading'])} mm per sensor reading, average humidity "
            f"{n(f['average_humidity_pct'])}% ({n(f['sensor_readings'])} readings over {n(f['days_with_data'])} days).")
    if "hottest_month" in f:
        text += (f" Hottest month: {f['hottest_month']} ({n(f['hottest_month_avg_temperature_c'])}°C); coolest: "
                 f"{f['coolest_month']} ({n(f['coolest_month_avg_temperature_c'])}°C). Wettest: {f['wettest_month']} "
                 f"({n(f['wettest_month_avg_rainfall_mm'])} mm per reading); driest: {f['driest_month']} "
                 f"({n(f['driest_month_avg_rainfall_mm'])} mm per reading).")
    return text


def _render_weather_impact(res: ToolResult) -> str:
    f = res.facts
    text = (f"Over {n(f['days_analysed'])} days ({f['period']}), rainfall has a {f['rainfall_relationship']}, "
            f"{f['rainfall_direction']} relationship with daily arrivals (correlation {n(f['rainfall_correlation'])}), "
            f"and temperature a {f['temperature_relationship']} one ({n(f['temperature_correlation'])}). On heavy-rain "
            f"days (≥{n(f['heavy_rain_day_threshold_mm_per_reading'])} mm per reading) arrivals averaged "
            f"{n(f['average_daily_arrivals_on_heavy_rain_days_quintal'])} quintals per day versus "
            f"{n(f['average_daily_arrivals_on_other_days_quintal'])} on other days")
    if f.get("difference_pct") is not None:
        text += f" ({n(f['difference_pct'])}%)"
    return text + "."


def _render_transport(res: ToolResult) -> str:
    f, scope = res.facts, _scope(res)
    lines = [f"Average transit time by destination warehouse ({f['ranking']})" + (f" for {scope}" if scope else "") + ":"]
    for i, r in enumerate(res.rows[:6], 1):
        lines.append(f"{i}. {r['warehouse']} — {n(r['average_transit_hours'])} hours over {n(r['total_trips'])} trips "
                     f"(avg distance {n(r['average_distance_km'])} km)")
    lines.append(f"Overall average: {n(f['overall_average_transit_hours'])} hours across {n(f['trips_matching'])} trips.")
    return "\n".join(lines)


def _render_profile(res: ToolResult) -> str:
    f = res.facts
    text = (f"{f['mandi']} ({f['mandi_type']} mandi, {f['district']} district, state: {f['state']}): "
            f"{n(f['total_arrivals_quintal'])} quintals of arrivals across {n(f['crops_traded'])} crops; "
            f"top crop is {f['top_crop']}.")
    if f.get("pct_price_records_below_msp") is not None:
        text += f" {n(f['pct_price_records_below_msp'])}% of its {n(f['price_records'])} price records were below MSP."
    if f.get("risk_score") is not None:
        text += f" Risk score: {n(f['risk_score'])} ({f['risk_category']})."
    if f.get("average_transit_hours") is not None:
        text += f" Average transit time: {n(f['average_transit_hours'])} hours over {n(f['transport_trips'])} trips."
    return text


def _render_help(res: ToolResult) -> str:
    f = res.facts
    text = ""
    if f.get("unknown_mandi"):
        text = _unknown_mandi(res) + "\n\n"
    text += (f"I answer questions from real mandi data ({f['date_from']} to {f['date_to']}): {n(f['mandis'])} mandis "
             f"in {', '.join(f['states'])}, crops {', '.join(f['crops'])}. I can help with arrivals, prices vs MSP, "
             "price trends and forecasts, mandi risk, weather, and transport delays.\n\nTry asking:\n"
             + "\n".join(f"• {q}" for q in f["example_questions"][:6]))
    return text


_RENDERERS = {
    "arrivals": _render_arrivals,
    "turnover": _render_turnover,
    "season": _render_season,
    "crop_list": _render_crop_list,
    "data_coverage": _render_data_coverage,
    "arrivals_comparison": _render_arrivals_comparison,
    "arrivals_trend": _render_arrivals_trend,
    "prices": _render_prices,
    "price_trend": _render_price_trend,
    "sell_advice": _render_sell_advice,
    "risk": _render_risk,
    "weather": _render_weather,
    "weather_impact": _render_weather_impact,
    "transport": _render_transport,
    "mandi_profile": _render_profile,
    "help": _render_help,
}
