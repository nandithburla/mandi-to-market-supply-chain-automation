"""Weather tools: period summaries and the relationship between weather and arrivals.

Rainfall note: weather_daily.total_rainfall_mm is the SUM of all sensor readings on a day (dozens of
sensors), so it is not a physical rainfall amount. The assistant therefore reports the average rainfall
per sensor reading (total / number of readings), which is a meaningful "how much did it rain" figure.
"""

from __future__ import annotations

from agent.catalog import get_catalog
from agent.entities import Entities
from agent.tools.base import ToolResult, period_text, query, query_df, r2, where

LOCATION_NOTE = ("Weather readings in this dataset are not tied to individual mandis or states, so they "
                 "describe overall conditions for the whole region.")
RAIN_PER_READING = "SUM(total_rainfall_mm) / SUM(sensor_reading_count)"


def weather_summary(ents: Entities) -> ToolResult:
    cat = get_catalog()
    w, p = where(ents, crop_col=None, mandi_col=None, state_col=None, date_col="date")
    rows = query(
        f"SELECT strftime('%Y-%m', date) AS month, ROUND(AVG(avg_temperature_c), 2) AS avg_temperature_c, "
        f"ROUND({RAIN_PER_READING}, 2) AS avg_rainfall_mm_per_reading, "
        f"ROUND(AVG(avg_humidity_pct), 2) AS avg_humidity_pct, COUNT(*) AS days, "
        f"SUM(sensor_reading_count) AS readings FROM weather_daily WHERE {w} GROUP BY month ORDER BY month", p)
    res = ToolResult("weather", rows=rows, filters=ents.to_filters(), empty=not rows)
    if not rows:
        return res
    o = query(f"SELECT ROUND(AVG(avg_temperature_c), 2) t, ROUND({RAIN_PER_READING}, 2) r, "
              f"ROUND(AVG(avg_humidity_pct), 2) h, COUNT(*) d, SUM(sensor_reading_count) n, "
              f"ROUND(MAX(total_rainfall_mm * 1.0 / sensor_reading_count), 2) maxr "
              f"FROM weather_daily WHERE {w}", p)[0]
    res.facts = {
        "period": period_text(ents, cat.date_min, cat.date_max),
        "average_temperature_c": o["t"], "average_rainfall_mm_per_reading": o["r"],
        "average_humidity_pct": o["h"], "days_with_data": o["d"], "sensor_readings": o["n"],
        "wettest_day_average_rainfall_mm": o["maxr"],
    }
    if len(rows) > 1:
        hot = max(rows, key=lambda r: r["avg_temperature_c"])
        cool = min(rows, key=lambda r: r["avg_temperature_c"])
        wet = max(rows, key=lambda r: r["avg_rainfall_mm_per_reading"])
        dry = min(rows, key=lambda r: r["avg_rainfall_mm_per_reading"])
        res.facts.update({
            "hottest_month": hot["month"], "hottest_month_avg_temperature_c": hot["avg_temperature_c"],
            "coolest_month": cool["month"], "coolest_month_avg_temperature_c": cool["avg_temperature_c"],
            "wettest_month": wet["month"], "wettest_month_avg_rainfall_mm": wet["avg_rainfall_mm_per_reading"],
            "driest_month": dry["month"], "driest_month_avg_rainfall_mm": dry["avg_rainfall_mm_per_reading"],
        })
    if ents.states or ents.mandis or ents.district:
        res.notes.append(LOCATION_NOTE)
    res.chart_hint = {"type": "line", "x": "month", "y": ["avg_temperature_c", "avg_rainfall_mm_per_reading"], "unit": ""}
    return res


def weather_impact(ents: Entities) -> ToolResult:
    """How do rainfall and temperature relate to daily arrival volumes?"""
    cat = get_catalog()
    w, p = where(ents, crop_col=None, mandi_col=None, state_col=None, date_col="w.date")
    df = query_df(
        "SELECT date(w.date) AS day, w.total_rainfall_mm * 1.0 / w.sensor_reading_count AS rain_mm, "
        "w.avg_temperature_c AS temp_c, w.avg_humidity_pct AS humidity, a.qtl AS arrivals_quintal "
        "FROM weather_daily w JOIN (SELECT date(arrival_date) AS d, SUM(quantity_quintal) AS qtl "
        "FROM arrivals_features GROUP BY d) a ON date(w.date) = a.d "
        f"WHERE {w}", p).dropna()
    res = ToolResult("weather_impact", filters=ents.to_filters())
    if len(df) < 10:
        res.empty = True
        return res
    rain_corr = df["rain_mm"].corr(df["arrivals_quintal"])
    temp_corr = df["temp_c"].corr(df["arrivals_quintal"])
    hum_corr = df["humidity"].corr(df["arrivals_quintal"])
    threshold = df["rain_mm"].quantile(0.75)
    wet = df[df["rain_mm"] >= threshold]["arrivals_quintal"].mean()
    other = df[df["rain_mm"] < threshold]["arrivals_quintal"].mean()

    def strength(c):
        a = abs(c)
        return "very weak" if a < 0.1 else "weak" if a < 0.3 else "moderate" if a < 0.5 else "strong"

    def direction(c):
        return "positive (more rain/heat, more arrivals)" if c > 0 else "negative (more rain/heat, fewer arrivals)"

    res.rows = [
        {"factor": "rainfall", "correlation_with_daily_arrivals": r2(rain_corr), "strength": strength(rain_corr)},
        {"factor": "temperature", "correlation_with_daily_arrivals": r2(temp_corr), "strength": strength(temp_corr)},
        {"factor": "humidity", "correlation_with_daily_arrivals": r2(hum_corr), "strength": strength(hum_corr)},
    ]
    res.facts = {
        "period": period_text(ents, cat.date_min, cat.date_max),
        "days_analysed": len(df),
        "rainfall_correlation": r2(rain_corr), "rainfall_relationship": strength(rain_corr),
        "rainfall_direction": direction(rain_corr),
        "temperature_correlation": r2(temp_corr), "temperature_relationship": strength(temp_corr),
        "heavy_rain_day_threshold_mm_per_reading": r2(threshold),
        "average_daily_arrivals_on_heavy_rain_days_quintal": r2(wet),
        "average_daily_arrivals_on_other_days_quintal": r2(other),
        "difference_pct": r2((wet / other - 1) * 100) if other else None,
    }
    res.notes.append("Correlation shows whether two things move together; it does not prove that one causes the other.")
    if ents.crops:
        res.notes.append("This analysis uses total daily arrivals of all crops.")
    res.chart_hint = {"type": "bar", "x": "factor", "y": ["correlation_with_daily_arrivals"], "unit": "r"}
    return res
