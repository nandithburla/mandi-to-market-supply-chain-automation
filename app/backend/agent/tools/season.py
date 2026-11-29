"""Crop seasons (Rabi / Kharif / Zaid) and seasonal arrival patterns.

IMPORTANT: the database has NO season column. Two kinds of information are therefore kept apart:
  * GENERAL AGRICULTURAL KNOWLEDGE (below, clearly labelled): which crops are usually Rabi/Kharif/Zaid in
    north India and their usual sowing/harvest months. This is not database data.
  * DATABASE RESULTS: the real month-by-month arrivals of those crops, from arrivals_features
    (peak arrival month, share of arrivals in the usual harvest months).
"""

from __future__ import annotations

import calendar

from agent.catalog import get_catalog
from agent.entities import Entities, fmt_date
from agent.tools.base import ToolResult, query, r2, where

# General knowledge (north India). Not from the database; answers label it as such.
SEASONS = {
    "Rabi": {"sowing": "October–December", "harvest": "March–May", "harvest_months": [3, 4, 5],
             "typical_crops": ["Wheat", "Mustard", "Barley", "Gram (chickpea)", "Peas"]},
    "Kharif": {"sowing": "June–July (with the monsoon)", "harvest": "September–November",
               "harvest_months": [9, 10, 11],
               "typical_crops": ["Rice", "Basmati", "Maize", "Cotton", "Soybean", "Bajra"]},
    "Zaid": {"sowing": "March–April", "harvest": "May–June", "harvest_months": [5, 6],
             "typical_crops": ["Watermelon", "Muskmelon", "Cucumber", "Moong"]},
}
# Sugarcane is a long-duration crop (about 10–18 months), planted in spring or autumn; it is not a
# single-season crop, so it is reported separately.
LONG_DURATION = {"Sugarcane": "long-duration crop (about 10–18 months; planted in spring or autumn)"}


def season_of(crop: str) -> str:
    for name, s in SEASONS.items():
        if crop in s["typical_crops"]:
            return name
    return "Long-duration" if crop in LONG_DURATION else "unknown"


def season_info(ents: Entities) -> ToolResult:
    cat = get_catalog()
    seasons = list(ents.seasons)
    # "seasonal pattern of wheat" -> the season(s) of the named crops
    if not seasons and ents.crops:
        seasons = list(dict.fromkeys(season_of(c) for c in ents.crops if season_of(c) in SEASONS))
    if not seasons:
        seasons = list(SEASONS)
    crops = list(ents.crops) or [c for c in cat.crops if season_of(c) in seasons]
    if not ents.crops and "Long-duration" not in seasons and len(seasons) == len(SEASONS):
        crops += [c for c in cat.crops if c in LONG_DURATION]

    rows = []
    if crops:
        e2 = Entities(crops=crops, states=ents.states, district=ents.district, mandis=ents.mandis,
                      date_from=ents.date_from, date_to=ents.date_to)
        w, p = where(e2, crop_col="crop", mandi_col="mandi_id", state_col="state",
                     date_col="arrival_date", district_col="district")
        monthly = query(f"SELECT crop, CAST(strftime('%m', arrival_date) AS INTEGER) AS m, "
                        f"ROUND(SUM(quantity_quintal), 2) AS q FROM arrivals_features WHERE {w} "
                        f"GROUP BY crop, m ORDER BY crop, m", p)
        for crop in crops:
            mrows = [r for r in monthly if r["crop"] == crop]
            if not mrows:
                continue
            total = sum(r["q"] or 0 for r in mrows)
            peak = max(mrows, key=lambda r: r["q"] or 0)
            s = season_of(crop)
            hm = SEASONS.get(s, {}).get("harvest_months", [])
            in_harvest = sum(r["q"] or 0 for r in mrows if r["m"] in hm)
            rows.append({
                "crop": crop,
                "season_general_knowledge": s,
                "usual_sowing": SEASONS.get(s, {}).get("sowing") or LONG_DURATION.get(crop),
                "usual_harvest": SEASONS.get(s, {}).get("harvest"),
                "peak_arrival_month_in_data": calendar.month_name[peak["m"]],
                "peak_month_arrivals_quintal": r2(peak["q"]),
                "total_arrivals_quintal": r2(total),
                "share_in_usual_harvest_months_pct": r2(100 * in_harvest / total) if (total and hm) else None,
            })
    res = ToolResult("season", rows=rows, filters=ents.to_filters(), empty=False)
    res.facts = {
        "seasons_asked": seasons,
        "general_knowledge": {s: {k: SEASONS[s][k] for k in ("sowing", "harvest", "typical_crops")} for s in seasons
                              if s in SEASONS},
        "crops_in_database_for_these_seasons": [r["crop"] for r in rows],
        "database_period": f"{fmt_date(cat.date_min)} – {fmt_date(cat.date_max)}",
    }
    res.notes.append("The database has no season field: season names and usual sowing/harvest months are general "
                     "agricultural knowledge for north India; arrival figures and peak months are from the database.")
    if any(s == "Zaid" for s in seasons) and not any(r["season_general_knowledge"] == "Zaid" for r in rows):
        res.notes.append("None of the typical Zaid crops are in this database, so there are no Zaid arrival figures.")
    res.chart_hint = {"type": "bar", "x": "crop", "y": ["total_arrivals_quintal"], "unit": "qtl"}
    return res
