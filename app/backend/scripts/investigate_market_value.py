"""
Investigation (read-only): why does market_value have more rows than arrivals_features?

market_value = arrivals_features LEFT JOIN price_features ON (mandi_id, crop, date).
If a (mandi, crop, date) key has several price records, every arrival on that key is repeated
once per price record, and its quantity is valued several times.

This script measures that, shows what the duplicate price records look like, and compares
candidate business rules. It does NOT change the pipeline or the database.

  python scripts/investigate_market_value.py [--db PATH] [--compare-db PATH] --out REPORT.md
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
from src import config  # noqa: E402

KEY = ["mandi_id", "crop", "price_date"]


def load(db: Path):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    af = pd.read_sql_query("SELECT * FROM arrivals_features", c)
    pf = pd.read_sql_query("SELECT * FROM price_features", c)
    mv = pd.read_sql_query("SELECT * FROM market_value", c)
    c.close()
    return af, pf, mv


def fmt(x, nd=2):
    return f"{x:,.{nd}f}" if isinstance(x, float) else f"{x:,}"


def table(lines, header, rows):
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "|".join("---" for _ in header) + "|")
    for r in rows:
        lines.append("| " + " | ".join(str(v) for v in r) + " |")
    lines.append("")


def analyse(db: Path) -> dict:
    af, pf, mv = load(db)
    raw = json.loads((config.DATA_RAW_DIR / "track3_price_and_msp.json").read_text(encoding="utf-8"))
    out = {"arrivals": len(af), "market_value_rows": len(mv), "extra_rows": len(mv) - len(af),
           "raw_price_records": len(raw), "raw_unique_record_ids": len({r["record_id"] for r in raw})}

    counts = pf.groupby(KEY).size()
    out["price_keys"] = len(counts)
    out["price_rows_per_key"] = counts.value_counts().sort_index().to_dict()
    multi = counts[counts > 1]
    out["keys_with_multiple_prices"] = len(multi)

    m = pf.merge(multi.rename("n").reset_index(), on=KEY)
    g = m.groupby(KEY)
    spread = (g["modal_price"].max() - g["modal_price"].min())
    out["multi_identical_modal"] = int((spread == 0).sum())
    out["multi_different_modal"] = int((spread > 0).sum())
    out["multi_spread_mean"] = float(spread.mean())
    out["multi_spread_max"] = float(spread.max())
    out["multi_spread_pct_of_price_mean"] = float((spread / g["modal_price"].mean() * 100).mean())
    out["multi_distinct_record_ids"] = bool((g["price_id"].nunique() == g.size()).all())
    out["multi_mixed_raw_labels"] = int((g["crop_name"].nunique() > 1).sum())
    out["multi_district_disagree"] = int((g["district"].nunique() > 1).sum())
    # Is the district on a price record reliable enough to tell records apart?
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    master = pd.read_sql_query("SELECT mandi_id, district AS master_district FROM mandis", c)
    c.close()
    known = pf[pf["district"] != "Unknown District"].merge(master, on="mandi_id", how="inner")
    out["price_rows_known_district"] = len(known)
    out["price_district_matches_master"] = int((known["district"] == known["master_district"]).sum())
    out["districts_per_mandi_in_prices_median"] = float(known.groupby("mandi_id")["district"].nunique().median())
    cols = ["price_id", "mandi_id", "crop_name", "crop", "price_date", "district", "min_price", "max_price",
            "modal_price", "msp_per_quintal"]
    out["examples"] = m.sort_values(KEY + ["price_id"])[cols].head(9).to_dict("records")

    # how many price records does each arrival match?
    pk = pf.rename(columns={"price_date": "arrival_date"})[["mandi_id", "crop", "arrival_date", "modal_price"]]
    matches = af.merge(pk.groupby(["mandi_id", "crop", "arrival_date"]).size().rename("n").reset_index(),
                       on=["mandi_id", "crop", "arrival_date"], how="left")["n"].fillna(0).astype(int)
    out["arrival_match_distribution"] = matches.value_counts().sort_index().to_dict()
    out["arrivals_matched"] = int((matches > 0).sum())
    out["arrivals_matched_multiple"] = int((matches > 1).sum())
    out["extra_rows_explained"] = int((matches[matches > 1] - 1).sum())

    # candidate business rules
    current = float(mv["estimated_market_value"].sum())
    def value_with(price_per_key: pd.Series) -> float:
        j = af.merge(price_per_key.rename("p").reset_index().rename(columns={"price_date": "arrival_date"}),
                     on=["mandi_id", "crop", "arrival_date"], how="left")
        assert len(j) == len(af)
        return float((j["quantity_quintal"] * j["p"]).sum())
    gp = pf.groupby(KEY)["modal_price"]
    out["value_current"] = current
    out["value_mean"] = value_with(gp.mean())
    out["value_median"] = value_with(gp.median())
    out["value_first"] = value_with(pf.sort_values("price_id").groupby(KEY)["modal_price"].first())
    out["matched_quantity"] = float(af.loc[matches > 0, "quantity_quintal"].sum())
    out["total_quantity"] = float(af["quantity_quintal"].sum())
    return out


def write_report(cur: dict, cmp: dict | None, path: Path):
    L = ["# Market Value Investigation: one arrival matched to several prices", "",
         f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} by "
         "`app/backend/scripts/investigate_market_value.py` (read-only; nothing was changed).", "",
         "Analysed database: the build with corrected crop labels and the ORIGINAL market-value join, i.e. the "
         "state before Rule A (`rebuild_and_validate.sh` → `cropfix`).", "",
         "`market_value` = `arrivals_features` LEFT JOIN `price_features` on (mandi_id, crop, date), "
         "then `estimated_market_value = quantity_quintal x modal_price`.", ""]

    L += ["## 1. The size of the problem", ""]
    table(L, ["Measure", "Value"], [
        ["Arrival rows (analytics table)", fmt(cur["arrivals"])],
        ["market_value rows", fmt(cur["market_value_rows"])],
        ["Extra rows", f"**{fmt(cur['extra_rows'])}**"],
        ["Arrivals that match at least one price", fmt(cur["arrivals_matched"])],
        ["Arrivals that match MORE than one price", fmt(cur["arrivals_matched_multiple"])],
        ["Extra rows explained by those multiple matches", f"{fmt(cur['extra_rows_explained'])} (= all of them)"],
    ])
    table(L, ["Price records matched by one arrival", "Arrival rows"],
          [[k, fmt(v)] for k, v in cur["arrival_match_distribution"].items()])

    L += ["## 2. What the duplicate price records are", ""]
    table(L, ["Measure", "Value"], [
        ["Raw price records / unique record_ids", f"{fmt(cur['raw_price_records'])} / {fmt(cur['raw_unique_record_ids'])}"],
        ["Distinct (mandi, crop, date) price keys", fmt(cur["price_keys"])],
        ["Keys with more than one price record", fmt(cur["keys_with_multiple_prices"])],
        ["...each record in a key has its own record_id", "yes" if cur["multi_distinct_record_ids"] else "no"],
        ["...keys where all modal prices are identical (true duplicates)", fmt(cur["multi_identical_modal"])],
        ["...keys where the modal prices differ", fmt(cur["multi_different_modal"])],
        ["...average gap between highest and lowest price in a key", f"₹{fmt(cur['multi_spread_mean'])} "
         f"({fmt(cur['multi_spread_pct_of_price_mean'])}% of the price)"],
        ["...largest gap", f"₹{fmt(cur['multi_spread_max'])}"],
        ["...keys mixing two raw spellings (e.g. Kanak + Wheat)", fmt(cur["multi_mixed_raw_labels"])],
        ["...keys whose records disagree on district", fmt(cur["multi_district_disagree"])],
        ["Price rows (with a mandi and a known district) whose district matches the mandi master",
         f"{fmt(cur['price_district_matches_master'])} of {fmt(cur['price_rows_known_district'])} "
         f"({cur['price_district_matches_master'] / cur['price_rows_known_district'] * 100:.1f}%)"],
        ["Different districts each mandi appears under in price data (median)",
         fmt(cur["districts_per_mandi_in_prices_median"], 0)],
    ])
    L += ["District on a price record is effectively random in this dataset (it rarely matches the mandi's own "
          "district), so a district disagreement does not mean the records come from different markets, and "
          "district cannot be used to choose between them.", ""]
    table(L, ["Price records per key", "Keys"], [[k, fmt(v)] for k, v in cur["price_rows_per_key"].items()])
    L += ["Examples:", ""]
    ex = cur["examples"]
    table(L, list(ex[0].keys()), [[(round(v, 2) if isinstance(v, float) else v) for v in r.values()] for r in ex])

    if cmp:
        L += ["## 3. Before vs after the crop-name correction", ""]
        table(L, ["Measure", "Before (original labels)", "After (corrected labels)"], [
            ["Keys with more than one price record", fmt(cmp["keys_with_multiple_prices"]), fmt(cur["keys_with_multiple_prices"])],
            ["Extra market_value rows", fmt(cmp["extra_rows"]), fmt(cur["extra_rows"])],
            ["Keys mixing raw spellings", fmt(cmp["multi_mixed_raw_labels"]), fmt(cur["multi_mixed_raw_labels"])],
        ])
        L += ["The problem existed in the original pipeline. Merging spellings exposes more of it, because "
              "e.g. a 'Kanak' and a 'Wheat' price for the same mandi and day are now recognised as the same crop.", ""]

    L += ["## 4. Candidate business rules and their effect", ""]
    cv = cur["value_current"]
    def row(name, v, note):
        return [name, f"₹{fmt(v)}", f"{(v / cv - 1) * 100:+.2f}%", note]
    table(L, ["Rule", "Total estimated market value", "vs current", "Comment"], [
        row("Current: one row per matching price (many-to-many)", cv, "arrivals on multi-price keys are counted 2-3 times"),
        row("A. Average the modal prices per (mandi, crop, date), then join", cur["value_mean"], "**proposed**"),
        row("B. Median modal price per key, then join", cur["value_median"], "same as A when a key has 2 records"),
        row("C. Keep the first price record (lowest record_id)", cur["value_first"], "arbitrary - discards real observations"),
    ])
    L += [f"Only {fmt(cur['matched_quantity'] / cur['total_quantity'] * 100)}% of arrival quantity has a same-day price at "
          "all, so every option values only that part of the arrivals (unchanged by any option).", ""]

    L += ["## 5. Conclusion", "",
          "- Every extra row comes from arrivals whose (mandi, crop, date) has more than one price record.",
          "- Those price records are **separate observations**, not copy-paste duplicates: each has its own "
          "record_id and, in most keys, a different modal price. Price records have no variety, grade or "
          "session field (arrival records have a variety, but prices cannot be linked to it), and their district "
          "is unreliable, so no price record can be matched to a specific arrival lot.",
          "- A mandi's modal price is a single representative price per commodity per day, and an arrival lot is "
          "sold once. So the correct relationship is **many arrivals → one price per (mandi, crop, date)**: "
          "aggregate the price observations first, then join. De-duplication alone (rule C) would throw away real "
          "observations; the current many-to-many join counts the same quantity several times.",
          "- **Correction (Rule A, approved and applied):** `feature_engineering.build_market_value` now averages modal "
          "price (and recomputes MSP gap / below-MSP from that average) per (mandi, crop, date) before the LEFT JOIN; "
          "tests assert one market-value row per arrival. Before/after figures: `database_validation.md`, section 10.", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=config.SQLITE_DB_PATH)
    ap.add_argument("--compare-db", type=Path, help="database built with the original crop labels")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    cur = analyse(a.db)
    cmp = analyse(a.compare_db) if a.compare_db else None
    write_report(cur, cmp, a.out)
    print(json.dumps({k: v for k, v in cur.items() if k != "examples"}, indent=1, default=str))
    if cmp:
        print("before (original labels):", {k: cmp[k] for k in ("keys_with_multiple_prices", "extra_rows", "value_current")})


if __name__ == "__main__":
    main()
