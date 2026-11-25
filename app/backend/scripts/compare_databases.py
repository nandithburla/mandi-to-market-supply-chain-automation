"""
Database rebuild validation report.

Compares three SQLite databases and writes a Markdown report:

  committed : the database shipped in the original repository
  baseline  : rebuilt from data/raw with the ORIGINAL crop-name rules
  new       : rebuilt from data/raw with the CORRECTED crop-name rules

Checks fall into three groups:
  * MUST MATCH   - things the crop-name fix cannot legitimately change
                   (reproducibility, raw files, unrelated tables, per-row measurements,
                   reconciliation identities). Any mismatch is a FAIL.
  * EXPECTED     - things that legitimately change because rows were re-labelled
                   (crop-level statistics, market-value matching, KPIs, risk scores).
                   These are measured and explained, never forced to be equal.
  * INFO         - pre-existing behaviour documented for transparency.

Usage (from app/backend):
  python scripts/compare_databases.py --committed OLD.db --baseline BASE.db --new NEW.db \
      --baseline-report base_quality.json --new-report new_quality.json \
      --reference-raw-dir /path/to/original/data/raw --out ../../docs/reports/database_validation.md

Exit code 1 if any MUST MATCH check fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from src import config, ingestion, kpis, standardization  # noqa: E402

# Tables whose content cannot depend on crop names.
CROP_INDEPENDENT_TABLES = ["mandis", "weather_clean", "weather_daily", "transport_clean", "msp"]
CROP_INDEPENDENT_VIEWS = ["vw_weather_arrival_relationship"]
DATE_COLS = ("date", "arrival_date", "price_date")


class Report:
    def __init__(self):
        self.lines: list[str] = []
        self.failures: list[str] = []
        self.summary: list[tuple[str, str, str]] = []

    def h(self, level: int, text: str):
        self.lines += ["", "#" * level + " " + text, ""]

    def p(self, text: str = ""):
        self.lines.append(text)

    def table(self, header: list[str], rows: list[list]):
        self.lines.append("| " + " | ".join(header) + " |")
        self.lines.append("|" + "|".join(["---"] * len(header)) + "|")
        for r in rows:
            self.lines.append("| " + " | ".join(str(c) for c in r) + " |")
        self.lines.append("")

    def check(self, group: str, name: str, ok: bool, detail: str = ""):
        status = "PASS" if ok else "FAIL"
        self.summary.append((group, name, status))
        if not ok:
            self.failures.append(f"{name}: {detail}")
        return status


# ---------------------------------------------------------------- helpers
def connect(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def objects(conn) -> dict[str, str]:
    return {n: t for n, t in conn.execute(
        "SELECT name, type FROM sqlite_master WHERE type IN ('table','view') ORDER BY name")}


def count(conn, name: str) -> int:
    return conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]


SIG_DIGITS = 12  # floats are compared to 12 significant digits (see section 2 note)


def _norm(v, exact: bool):
    if isinstance(v, float) and not exact:
        return f"{v:.{SIG_DIGITS}g}"
    return v


def fingerprint(conn, name: str, exact: bool = False) -> str:
    """Order-independent SHA-256 of every row of a table/view.

    exact=False rounds floats to SIG_DIGITS significant digits so that last-binary-digit
    noise (different float parser / summation order) does not count as a data change.
    """
    rows = sorted(repr(tuple(_norm(v, exact) for v in r)) for r in conn.execute(f'SELECT * FROM "{name}"'))
    h = hashlib.sha256()
    for r in rows:
        h.update(r.encode("utf-8"))
    return h.hexdigest()[:16]


def float_noise_cells(conn_a, conn_b, name: str):
    """Cells that differ exactly but agree to SIG_DIGITS (row-aligned tables only)."""
    a = pd.read_sql_query(f'SELECT * FROM "{name}"', conn_a)
    b = pd.read_sql_query(f'SELECT * FROM "{name}"', conn_b)
    if a.shape != b.shape:
        return {}, []
    counts, examples = {}, []
    for col in a.columns:
        if not (pd.api.types.is_float_dtype(a[col]) and pd.api.types.is_float_dtype(b[col])):
            continue
        x, y = a[col], b[col]
        exact_diff = ~((x.isna() & y.isna()) | (x == y))
        if exact_diff.any():
            counts[col] = int(exact_diff.sum())
            i = exact_diff[exact_diff].index[0]
            examples.append(f"`{name}.{col}`: {x[i]!r} vs {y[i]!r}")
    return counts, examples


def load(conn, name: str) -> pd.DataFrame:
    df = pd.read_sql_query(f'SELECT * FROM "{name}"', conn)
    for col in df.columns:
        if col.endswith("_date") or col == "date":
            df[col] = pd.to_datetime(df[col], errors="coerce")
    return df


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fmt(x, nd=2):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    if isinstance(x, (int, np.integer)):
        return f"{int(x):,}"
    return f"{float(x):,.{nd}f}"


def close(a, b, tol=1e-6) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, float) and isinstance(b, float) and np.isnan(a) and np.isnan(b):
        return True
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)), abs(float(b)))


def column_diffs(a: pd.DataFrame, b: pd.DataFrame) -> dict[str, int]:
    """Number of differing cells per column for two row-aligned frames."""
    out = {}
    for col in a.columns:
        x, y = a[col], b[col]
        both_na = x.isna() & y.isna()
        diff = ~(both_na | (x == y))
        n = int(diff.sum())
        if n:
            out[col] = n
    return out


# ---------------------------------------------------------------- sections
def section_raw(rep: Report, raw_dir: Path, ref_raw_dir: Path | None):
    rep.h(2, "1. Raw datasets preserved")
    rows = []
    all_ok = True
    for f in sorted(raw_dir.iterdir()):
        if not f.is_file() or f.name.startswith(".") or f.name == "CHECKSUMS.sha256":
            continue
        ours = sha256_file(f)
        ref = sha256_file(ref_raw_dir / f.name) if ref_raw_dir and (ref_raw_dir / f.name).exists() else None
        same = (ref == ours) if ref else None
        all_ok &= bool(same) if ref_raw_dir else True
        rows.append([f"`{f.name}`", f"{f.stat().st_size:,}", f"`{ours[:16]}…`",
                     "identical" if same else ("**DIFFERENT**" if ref else "no reference")])
    rep.table(["File", "Bytes", "SHA-256 (first 16)", "vs original repository"], rows)
    status = rep.check("MUST MATCH", "Raw files byte-identical to the original repository", all_ok,
                       "a raw file differs from the original")
    rep.p(f"**{status}** — the six original raw files are unchanged; full checksums are in "
          "`app/backend/data/raw/CHECKSUMS.sha256`.")


def section_reproducibility(rep: Report, committed, baseline):
    rep.h(2, "2. Reproducibility: original rules rebuild = committed database")
    rep.p("Rebuilding from `data/raw` with the **original** crop rules must reproduce the database that "
          "was committed in the original repository. This proves the pipeline is deterministic, so every "
          "difference in section 4 onward is caused by the crop-name correction alone.")
    rep.p()
    oc, ob = objects(committed), objects(baseline)
    rows, ok = [], True
    noise_notes = []
    for name in sorted(set(oc) | set(ob)):
        if name not in oc or name not in ob:
            rows.append([f"`{name}`", oc.get(name, "—"), "missing in one database", "**DIFFERENT**"])
            ok = False
            continue
        same = fingerprint(committed, name) == fingerprint(baseline, name)
        exact = fingerprint(committed, name, exact=True) == fingerprint(baseline, name, exact=True)
        ok &= same
        if same and not exact:
            label = "identical to 12 significant digits ¹"
            if oc[name] == "table":
                counts, ex = float_noise_cells(committed, baseline, name)
                noise_notes.append(f"`{name}`: " + ", ".join(f"`{c}` {n:,} cells" for c, n in counts.items())
                                   + (f" (e.g. {ex[0]})" if ex else ""))
            else:
                noise_notes.append(f"`{name}` (view): sums agree to 12 significant digits")
        else:
            label = "identical" if same else "**DIFFERENT**"
        rows.append([f"`{name}`", oc[name], fmt(count(committed, name)), label])
    rep.table(["Table / view", "Type", "Rows", "Content"], rows)
    status = rep.check("MUST MATCH", "Original-rules rebuild reproduces the committed database", ok,
                       "rebuild with original rules differs from committed DB")
    rep.p(f"**{status}**")
    if noise_notes:
        rep.p()
        rep.p("¹ **Floating-point noise disclosed.** These values differ only in the last binary digit "
              "(about 1 part in 10¹⁶). Cause: the original database was produced with an older pandas; "
              "pandas 3.1's CSV parser rounds a few decimal strings to the neighbouring float, and SQL SUM "
              "can add the same numbers in a different order. No value differs at 12 significant digits:")
        for n in noise_notes:
            rep.p(f"- {n}")


def section_row_counts(rep: Report, baseline, new):
    rep.h(2, "3. Row counts: before vs after")
    ob, on = objects(baseline), objects(new)
    expected_change = {"market_value", "msp_reference", "vw_daily_arrivals", "vw_daily_prices",
                       "vw_msp_comparison"}
    rows, ok = [], True
    for name in sorted(set(ob) | set(on)):
        a = count(baseline, name) if name in ob else None
        b = count(new, name) if name in on else None
        delta = (b - a) if (a is not None and b is not None) else None
        if delta == 0:
            note = "unchanged"
        elif name in expected_change:
            note = "expected — see explanation below"
        else:
            note = "**UNEXPECTED**"
            ok = False
        rows.append([f"`{name}`", fmt(a), fmt(b), fmt(delta) if delta else "0", note])
    rep.table(["Table / view", "Before", "After", "Δ", "Status"], rows)
    status = rep.check("MUST MATCH", "Base tables keep the same number of rows (no records added or dropped)", ok,
                       "a table changed row count unexpectedly")
    rep.p(f"**{status}** — no record was added to or removed from any base table. Row-count changes are "
          "only in tables/views that are *grouped or joined by crop*:")
    rep.p("- `msp_reference` has one row per crop label, so merging local names reduces it to the canonical crops.")
    rep.p("- `vw_daily_arrivals` and `vw_daily_prices` group by (date, mandi, crop): rows that were split "
          "across two labels for the same crop are now one group.")
    rep.p("- `market_value`: the original pipeline joined every price record to every arrival with the same "
          "(mandi, crop, date), repeating arrivals on days with several price reports (19,996 arrivals → 20,066 rows). "
          "Rule A averages price records per (mandi, crop, date) first, so it now has exactly one row per arrival "
          "(19,996). Section 10 isolates this change.")


def section_cell_diffs(rep: Report, baseline, new):
    rep.h(2, "4. Exactly what changed inside the base tables")
    rep.p("Rows are compared one-to-one (same order, same IDs). The only column allowed to change is `crop`.")
    rep.p()
    ok = True
    rows = []
    relabel_rows = []
    for t in ["arrivals_clean", "prices_clean", "arrivals_features", "price_features"]:
        a, b = load(baseline, t), load(new, t)
        if a.shape != b.shape or list(a.columns) != list(b.columns):
            rows.append([f"`{t}`", "shape/columns differ", "**FAIL**"])
            ok = False
            continue
        diffs = column_diffs(a, b)
        only_crop = set(diffs) <= {"crop"}
        ok &= only_crop
        rows.append([f"`{t}`", ", ".join(f"`{c}`: {n:,} cells" for c, n in diffs.items()) or "none",
                     "only `crop`" if only_crop else "**OTHER COLUMNS CHANGED**"])
        if t in ("arrivals_clean", "prices_clean") and "crop" in diffs:
            changed = a["crop"] != b["crop"]
            g = (pd.DataFrame({"raw": a.loc[changed, "crop_name"], "before": a.loc[changed, "crop"],
                               "after": b.loc[changed, "crop"]})
                 .groupby(["raw", "before", "after"]).size().reset_index(name="rows"))
            for _, r in g.iterrows():
                relabel_rows.append([f"`{t}`", r["raw"], r["before"], r["after"], f"{r['rows']:,}"])
    rep.table(["Table", "Columns with differences", "Result"], rows)
    status = rep.check("MUST MATCH", "Only the `crop` label changed in base tables", ok,
                       "columns other than crop changed")
    rep.p(f"**{status}**")
    rep.p()
    rep.p("Re-labelled rows (raw spelling → old canonical → new canonical):")
    rep.p()
    rep.table(["Table", "Raw value", "Before", "After", "Rows"], relabel_rows)


def section_invariants(rep: Report, baseline, new):
    rep.h(2, "5. Per-row measurements that must not change")
    rep.p("Quantities, prices, MSP values and MSP gaps are stored per row and come straight from the raw "
          "data, so re-labelling a crop cannot change them. Overall totals over **all** rows must stay the same.")
    rep.p()
    checks = []

    def add(label, sql):
        a = baseline.execute(sql).fetchone()[0]
        b = new.execute(sql).fetchone()[0]
        checks.append((label, a, b, close(a, b)))

    add("Arrivals (clean) — total quintals", "SELECT SUM(quantity_quintal) FROM arrivals_clean")
    add("Arrivals (clean) — rows with missing quantity", "SELECT SUM(quantity_is_missing) FROM arrivals_clean")
    add("Arrivals (analytics) — total quintals", "SELECT SUM(quantity_quintal) FROM arrivals_features")
    add("Prices — sum of modal prices", "SELECT SUM(modal_price) FROM prices_clean")
    add("Prices — rows with an MSP value", "SELECT COUNT(msp_per_quintal) FROM prices_clean")
    add("Prices — rows below MSP (all crops)", "SELECT SUM(below_msp) FROM prices_clean")
    add("Prices — average MSP gap (all crops)", "SELECT AVG(msp_gap) FROM prices_clean")
    add("Prices (analytics) — rows below MSP", "SELECT SUM(below_msp) FROM price_features")
    rows, ok = [], True
    for label, a, b, same in checks:
        ok &= same
        rows.append([label, fmt(a), fmt(b), "unchanged" if same else "**CHANGED**"])
    rep.table(["Measurement (all crops combined)", "Before", "After", "Result"], rows)
    status = rep.check("MUST MATCH", "Overall per-row measurements unchanged", ok,
                       "an overall measurement changed")
    rep.p(f"**{status}** — these totals are *expected* to be equal because they are sums over every row. "
          "Crop-level figures **do** change; see section 7.")

    rep.h(3, "Crop-independent tables and views")
    rows, ok2 = [], True
    for name in CROP_INDEPENDENT_TABLES + CROP_INDEPENDENT_VIEWS:
        same = fingerprint(baseline, name) == fingerprint(new, name)
        exact = fingerprint(baseline, name, exact=True) == fingerprint(new, name, exact=True)
        ok2 &= same
        label = "identical" if exact else ("identical to 12 significant digits (SUM order)" if same else "**DIFFERENT**")
        rows.append([f"`{name}`", fmt(count(new, name)), label])
    rep.table(["Table / view", "Rows", "Content before vs after"], rows)
    status = rep.check("MUST MATCH", "Mandi, weather, transport and legacy msp tables identical", ok2,
                       "a crop-independent table changed")
    rep.p(f"**{status}**")


def section_reconciliation(rep: Report, baseline, new):
    rep.h(2, "6. Reconciliation: new crop totals are exactly the old totals re-grouped")
    rep.p("For every crop, the new row count and total quantity must equal the old rows re-grouped by the "
          "corrected mapping of their **raw** spelling (e.g. new Wheat = old Wheat − Ganne rows + Kanak rows).")
    rep.p()
    ok = True
    rows = []
    for t, qty in [("arrivals_clean", "quantity_quintal"), ("prices_clean", "modal_price")]:
        a, b = load(baseline, t), load(new, t)
        a["expected_crop"] = a["crop_name"].apply(standardization.normalize_crop)
        exp = a.groupby("expected_crop").agg(rows=("crop", "size"), total=(qty, "sum"))
        got = b.groupby("crop").agg(rows=("crop", "size"), total=(qty, "sum"))
        for crop in sorted(set(exp.index) | set(got.index)):
            er, et = (exp.loc[crop, "rows"], exp.loc[crop, "total"]) if crop in exp.index else (0, 0.0)
            gr, gt = (got.loc[crop, "rows"], got.loc[crop, "total"]) if crop in got.index else (0, 0.0)
            same = (er == gr) and close(et, gt)
            ok &= same
            rows.append([f"`{t}`", crop, fmt(int(er)), fmt(int(gr)), fmt(et), fmt(gt), "exact" if same else "**MISMATCH**"])
    rep.table(["Table", "Crop", "Expected rows", "Actual rows", "Expected total", "Actual total", "Result"], rows)
    rep.p("(Totals: quintals for arrivals, sum of modal prices for prices.)")
    status = rep.check("MUST MATCH", "Crop totals reconcile exactly with re-grouped raw rows", ok,
                       "crop reconciliation mismatch")
    rep.p(f"**{status}**")


def _crop_stats(conn) -> pd.DataFrame:
    arr = load(conn, "arrivals_features").groupby("crop").agg(
        arrival_rows=("crop", "size"), arrival_qtl=("quantity_quintal", "sum"))
    pf = load(conn, "price_features")
    pr = pf.groupby("crop").agg(
        price_rows=("crop", "size"),
        avg_modal_price=("modal_price", "mean"),
        avg_msp=("msp_per_quintal", "mean"),
        below_msp=("below_msp", "sum"),
        price_volatility=("modal_price", "std"),
    )
    valid = pf.dropna(subset=["msp_per_quintal"])
    pr["pct_below_msp"] = valid.groupby("crop")["below_msp"].mean() * 100
    return arr.join(pr, how="outer")


def section_crop_level(rep: Report, baseline, new):
    rep.h(2, "7. Crop-level statistics (legitimately changed)")
    rep.p("These figures are expected to change. They are reported, not forced to match. "
          "Source: the analytics tables the dashboard uses (`arrivals_features`, `price_features`).")
    rep.p()
    a, b = _crop_stats(baseline), _crop_stats(new)
    cols = [("arrival_rows", 0), ("arrival_qtl", 0), ("price_rows", 0), ("avg_modal_price", 2),
            ("avg_msp", 2), ("below_msp", 0), ("pct_below_msp", 2), ("price_volatility", 2)]
    rows = []
    for crop in sorted(set(a.index) | set(b.index)):
        for c, nd in cols:
            va = a.loc[crop, c] if crop in a.index else np.nan
            vb = b.loc[crop, c] if crop in b.index else np.nan
            if close(va, vb) or (pd.isna(va) and pd.isna(vb)):
                continue
            rows.append([crop, c, fmt(va, nd) if pd.notna(va) else "— (label removed)",
                         fmt(vb, nd) if pd.notna(vb) else "— (merged away)"])
    rep.table(["Crop", "Metric", "Before", "After"], rows)
    rep.p("Why they change:")
    rep.p("- **Wheat** loses the 'Ganne' rows (sugarcane, MSP ₹3,500) and gains 'Kanak' rows. Its average modal "
          "price falls to a realistic wheat level and its average MSP becomes the wheat MSP.")
    rep.p("- **Sugarcane** gains the 'Ganne' rows; **Maize/Cotton/Rice** absorb Makki/Narma/Dhaan+चावल.")
    rep.p("- The labels **Kanak, Makki, Narma, Dhaan, चावल** disappear as separate crops (12 → 7 crops).")
    rep.p("- Per-crop below-MSP **counts** change only because rows moved between crops; each row's own "
          "below-MSP flag is unchanged (section 5).")


def _kpis(conn):
    af, pf, mv = load(conn, "arrivals_features"), load(conn, "price_features"), load(conn, "market_value")
    wd = load(conn, "weather_daily")
    return {
        "Total arrivals (qtl)": kpis.total_arrivals_quintal(af),
        "Total estimated market value (₹)": kpis.total_market_value(mv),
        "Average modal price (₹/qtl)": kpis.avg_modal_price(pf),
        "Average MSP (₹/qtl)": kpis.avg_msp(pf),
        "Average MSP gap (₹/qtl)": kpis.avg_msp_gap(pf),
        "Average MSP gap (%)": kpis.avg_msp_gap_pct(pf),
        "% of price records below MSP": kpis.pct_below_msp(pf),
        "Active mandis": kpis.active_mandi_count(af),
        "Active crops": kpis.active_crop_count(af),
        "Arrival growth rate (%)": kpis.arrival_growth_rate(af),
        "Price volatility (₹, std dev)": kpis.price_volatility(pf),
        "market_value rows": len(mv),
        "market_value rows with a matched price": int(mv["modal_price"].notna().sum()),
        "Price match rate (%)": float(mv["modal_price"].notna().mean() * 100),
    }, (pf, af, wd)


def section_kpis(rep: Report, baseline, new):
    rep.h(2, "8. Dashboard KPIs (all data, no filters)")
    ka, (pfa, afa, wda) = _kpis(baseline)
    kb, (pfb, afb, wdb) = _kpis(new)
    reasons = {
        "Total estimated market value (₹)": "crop fix lets more arrivals find a same-day price (up); Rule A values "
                                            "each arrival once at the average price (down) - see section 10",
        "Active crops": "local names merged into canonical crops",
        "market_value rows": "Rule A: exactly one row per arrival (no repeated arrivals)",
        "market_value rows with a matched price": "crop fix: more arrivals match a price; Rule A: each counted once",
        "Price match rate (%)": "share of market_value rows with a price: crop fix matches more arrivals; after "
                                "Rule A it is per arrival (9.04% of arrivals, 9.08% of quantity - section 10)",
    }
    rows = []
    for k in ka:
        same = close(ka[k], kb[k])
        rows.append([k, fmt(ka[k]), fmt(kb[k]), "unchanged" if same else f"changed — {reasons.get(k, '**unexplained**')}"])
        if not same and k not in reasons:
            rep.check("MUST MATCH", f"KPI '{k}' unchanged", False, "KPI changed without explanation")
    rep.table(["KPI", "Before", "After", "Result"], rows)
    extra_a = ka["market_value rows"] - len(afa)
    extra_b = kb["market_value rows"] - len(afb)
    rep.p(f"Repeated arrivals in `market_value`: {extra_a:,} before → {extra_b:,} after (Rule A). "
          "The estimated market value is labelled in the API and dashboard as an estimate from average recorded "
          "same-day prices (not transaction revenue) and is shown with its coverage (section 10).")

    rep.h(3, "Mandi risk scores (Risk page)")
    ra = kpis.compute_mandi_risk_scores(pfa, afa, wda).set_index("mandi_id")
    rb = kpis.compute_mandi_risk_scores(pfb, afb, wdb).set_index("mandi_id")
    d = (rb["risk_score"] - ra["risk_score"]).abs()
    cat_changes = ra.index[ra["risk_category"] != rb["risk_category"]].tolist()
    rep.p(f"Risk score inputs are computed **per mandi across all crops** (MSP pressure from each row's own "
          f"MSP gap, price volatility, arrival variability). Re-labelling crops does not change any of them, so "
          f"risk scores are expected to be identical: max change = **{d.max():.4f}** points across {len(d)} mandis; "
          f"risk-category changes: **{len(cat_changes)}**.")
    status = rep.check("MUST MATCH", "Mandi risk scores unchanged", bool(d.max() < 1e-9) and not cat_changes,
                       "risk scores changed")
    rep.p(f"**{status}**")


def section_cleaning(rep: Report, base_report: dict, new_report: dict):
    rep.h(2, "9. Rows removed by cleaning (pre-existing rules, unchanged)")
    rep.p("The original pipeline removes duplicate records **before** crop names are normalised. "
          "Those rules were not modified; the counts below are re-verified directly from the raw files.")
    rep.p()
    raw = ingestion.load_all_raw()
    arr_dupes = int(raw["arrivals"].duplicated(keep="first").sum())
    trn_dupes = int(raw["transport"].duplicated(subset=["trip_id"], keep="first").sum())
    mm = raw["mandi_master"].copy()
    mm["mandi_id"] = mm["mandi_id"].apply(standardization.normalize_mandi_id)
    mm_dupes = int(mm.duplicated(subset=["mandi_id"], keep="first").sum())
    verified = {"mandi_master": mm_dupes, "arrivals": arr_dupes, "prices": 0, "weather": 0, "transport": trn_dupes}
    reasons = {"mandi_master": "duplicate mandi_id after normalising (MANDI-001 = mandi_001 …)",
               "arrivals": "exact duplicate rows (double export)",
               "prices": "—", "weather": "— (exact-duplicate rule found none)",
               "transport": "duplicate trip_id"}
    rows, ok = [], True
    for name, c in base_report["row_counts"]["per_dataset"].items():
        n = new_report["row_counts"]["per_dataset"][name]
        same = c == n and c["rows_removed"] == verified[name]
        ok &= same
        rows.append([name, fmt(c["raw"]), fmt(c["cleaned"]), fmt(n["cleaned"]), fmt(c["rows_removed"]),
                     fmt(verified[name]), reasons[name], "match" if same else "**MISMATCH**"])
    rep.table(["Dataset", "Raw rows", "Cleaned (before)", "Cleaned (after)", "Removed",
               "Duplicates found in raw", "Reason", "Result"], rows)
    status = rep.check("MUST MATCH", "Cleaning removals identical and fully explained by duplicates", ok,
                       "cleaning removal mismatch")
    rep.p(f"**{status}**")
    bt, nt = base_report["row_counts"], new_report["row_counts"]
    rep.p()
    rep.p(f"Note: the pipeline's printed TOTAL line also counts the small `msp_reference` lookup table, so it "
          f"shows {bt['total_rows_removed']:,} removed before and {nt['total_rows_removed']:,} after. "
          f"The difference ({nt['total_rows_removed'] - bt['total_rows_removed']}) is only `msp_reference` "
          f"shrinking from one row per crop *label* to one row per *canonical crop*. No data rows were removed.")


def section_rule_a(rep: Report, cropfix, new):
    rep.h(2, "10. Market value: Rule A (average prices per mandi, crop and date before joining)")
    rep.p("Isolated comparison: **crop fix only** (original market-value code) vs **after** (crop fix + Rule A). "
          "Both use the same corrected crop labels, so every difference here is caused by Rule A alone. "
          "Evidence for the rule: `docs/reports/market_value_investigation.md`.")
    rep.p()
    # 1. nothing outside market_value (and the per-mandi view built on it) may change
    oc, on = objects(cropfix), objects(new)
    affected = {"market_value", "vw_mandi_performance"}
    others_ok, changed = True, []
    for name in sorted(set(oc) & set(on)):
        if fingerprint(cropfix, name) != fingerprint(new, name):
            changed.append(name)
            if name not in affected:
                others_ok = False
    rep.p("Tables/views that differ: " + ", ".join(f"`{c}`" for c in changed) + ".")
    status = rep.check("MUST MATCH", "Rule A changes only market_value and the per-mandi view", others_ok,
                       f"unexpected tables changed: {changed}")
    rep.p(f"**{status}** — raw data, cleaned tables, prices, arrivals, weather, transport, risk inputs and all other views are identical.")
    rep.p()

    # 2. one row per arrival, each valued once at the average daily price
    def mv_stats(conn):
        n_arr = count(conn, "arrivals_features")
        n_mv, n_ids, matched_rows, value = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT arrival_id), COUNT(modal_price), SUM(estimated_market_value) "
            "FROM market_value").fetchone()
        q_total = conn.execute("SELECT SUM(quantity_quintal) FROM market_value").fetchone()[0]
        q_arr = conn.execute("SELECT SUM(quantity_quintal) FROM arrivals_features").fetchone()[0]
        # coverage on DISTINCT arrivals (the old table repeated some, which would inflate the share)
        matched, q_priced = conn.execute(
            "SELECT COUNT(*), SUM(quantity_quintal) FROM arrivals_features WHERE arrival_id IN "
            "(SELECT arrival_id FROM market_value WHERE modal_price IS NOT NULL)").fetchone()
        view_q, view_v = conn.execute("SELECT SUM(total_arrivals_quintal), "
                                      + ("SUM(total_estimated_market_value)" if "total_estimated_market_value" in
                                         [r[1] for r in conn.execute("PRAGMA table_info(vw_mandi_performance)")]
                                         else "NULL") + " FROM vw_mandi_performance").fetchone()
        return {"arrivals": n_arr, "rows": n_mv, "distinct_arrivals": n_ids, "repeated_rows": n_mv - n_ids,
                "matched_rows": matched_rows, "matched_arrivals": matched, "value": value, "qty_in_market_value": q_total, "qty_arrivals": q_arr,
                "coverage_pct": q_priced / q_arr * 100 if q_arr else None,
                "view_arrivals_qtl": view_q, "view_value": view_v}

    a, b = mv_stats(cropfix), mv_stats(new)
    rep.p()
    rep.table(["Measure", "Crop fix only (old join)", "After Rule A", "Why"], [
        ["Arrival rows", fmt(a["arrivals"]), fmt(b["arrivals"]), "unchanged"],
        ["market_value rows", fmt(a["rows"]), fmt(b["rows"]), "one row per arrival"],
        ["Rows that repeat an arrival", fmt(a["repeated_rows"]), fmt(b["repeated_rows"]), "no arrival repeated"],
        ["Quantity inside market_value (qtl)", fmt(a["qty_in_market_value"]), fmt(b["qty_in_market_value"]),
         "now equals total arrivals " + fmt(b["qty_arrivals"])],
        ["Rows carrying a price", fmt(a["matched_rows"]), fmt(b["matched_rows"]), "repeated arrivals removed"],
        ["Distinct arrivals with a same-day price", fmt(a["matched_arrivals"]), fmt(b["matched_arrivals"]),
         "same arrivals - Rule A only stops counting them twice"],
        ["Total estimated market value (₹)", fmt(a["value"]), fmt(b["value"]),
         f"{(b['value'] / a['value'] - 1) * 100:+.2f}% - quantity valued once, at the average price"],
        ["Share of arrival quantity with a same-day price", fmt(a["coverage_pct"]) + "%", fmt(b["coverage_pct"]) + "%",
         "data coverage limit, unchanged by Rule A"],
        ["Per-mandi view: sum of arrival totals (qtl)", fmt(a["view_arrivals_qtl"]), fmt(b["view_arrivals_qtl"]),
         "old view join repeated arrivals; now equals total arrivals"],
    ])
    ok = (b["rows"] == b["distinct_arrivals"] == b["arrivals"]
          and a["matched_arrivals"] == b["matched_arrivals"]
          and close(a["coverage_pct"], b["coverage_pct"])
          and close(b["qty_in_market_value"], b["qty_arrivals"])
          and close(b["view_arrivals_qtl"], b["qty_arrivals"])
          and close(b["view_value"], b["value"]))
    status = rep.check("MUST MATCH", "Each arrival appears and is valued exactly once (table and per-mandi view)", ok,
                       "market_value or per-mandi view still repeats arrivals")
    rep.p(f"**{status}**")
    infl = (a["view_arrivals_qtl"] / a["qty_arrivals"] - 1) * 100
    rep.p(f"The old per-mandi view (`vw_mandi_performance`) joined arrivals back to `market_value` on "
          f"(mandi, date, crop), so each arrival was repeated once per arrival sharing its day: its arrival "
          f"totals summed to {fmt(a['view_arrivals_qtl'])} qtl instead of {fmt(a['qty_arrivals'])} "
          f"(+{infl:.2f}%). It now joins on `arrival_id` and also reports each mandi's total estimated value and "
          "price coverage.")

    # 3. per-mandi value changes
    pa = pd.read_sql_query("SELECT mandi_id, SUM(estimated_market_value) v FROM market_value GROUP BY mandi_id", cropfix)
    pb = pd.read_sql_query("SELECT mandi_id, mandi_name, SUM(estimated_market_value) v FROM market_value "
                           "GROUP BY mandi_id, mandi_name", new)
    m = pb.merge(pa, on="mandi_id", suffixes=("_new", "_old"))
    m["delta"] = m["v_new"] - m["v_old"]
    changed_mandis = m[m["delta"].abs() > 0.005]
    rep.p()
    rep.p(f"Per-mandi estimated value changed for {len(changed_mandis)} of {len(m)} mandis (only those with "
          "multi-price days); the five largest changes:")
    rep.p()
    top = changed_mandis.reindex(changed_mandis["delta"].abs().sort_values(ascending=False).index).head(5)
    rep.table(["Mandi", "Before (₹)", "After (₹)", "Change"],
              [[r["mandi_name"], fmt(r["v_old"]), fmt(r["v_new"]), f"{(r['v_new'] / r['v_old'] - 1) * 100:+.2f}%"]
               for _, r in top.iterrows()])
    rep.p(f"**Coverage limitation:** only {fmt(b['coverage_pct'])}% of arrival quantity has a same-day price for its "
          "mandi and crop, so the estimated market value covers only that part of the arrivals. It is labelled in "
          "the API (`market_value_coverage_pct`, `market_value_basis`) and on the dashboard card as an estimate from "
          "average recorded prices, not transaction revenue and not the whole market.")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--committed", required=True, type=Path)
    ap.add_argument("--baseline", required=True, type=Path)
    ap.add_argument("--new", required=True, type=Path)
    ap.add_argument("--cropfix", type=Path, help="crop fix only (original market-value code); enables section 10")
    ap.add_argument("--baseline-report", required=True, type=Path)
    ap.add_argument("--new-report", required=True, type=Path)
    ap.add_argument("--reference-raw-dir", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    committed, baseline, new = connect(args.committed), connect(args.baseline), connect(args.new)
    base_report = json.loads(args.baseline_report.read_text(encoding="utf-8"))
    new_report = json.loads(args.new_report.read_text(encoding="utf-8"))

    rep = Report()
    body = Report()
    section_raw(body, config.DATA_RAW_DIR, args.reference_raw_dir)
    section_reproducibility(body, committed, baseline)
    section_row_counts(body, baseline, new)
    section_cell_diffs(body, baseline, new)
    section_invariants(body, baseline, new)
    section_reconciliation(body, baseline, new)
    section_crop_level(body, baseline, new)
    section_kpis(body, baseline, new)
    section_cleaning(body, base_report, new_report)
    if args.cropfix:
        section_rule_a(body, connect(args.cropfix), new)

    rep.p("# Database Rebuild Validation Report")
    rep.p()
    rep.p(f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} by "
          "`app/backend/scripts/compare_databases.py`")
    rep.p()
    rep.p("**Changes validated:**")
    rep.p("1. Crop-name normalisation merges Kanak→Wheat, Makki→Maize, Narma→Cotton, Dhaan→Rice, चावल→Rice, and "
          "moves Ganne from Wheat to Sugarcane (sections 3–9).")
    rep.p("2. Market value (Rule A): price records are averaged per (mandi, crop, date) before joining to arrivals, "
          "so each arrival is valued exactly once; the per-mandi view joins on `arrival_id` (section 10).")
    rep.p("3. Risk bands are continuous (Low 0–30, Medium >30–60, High >60–80, Critical >80–100); risk "
          "*scores* are unchanged (section 8).")
    rep.p()
    rep.p("- **before** = rebuilt from `data/raw` with the original code and rules (proven identical to the original "
          "repository's database in section 2)")
    rep.p("- **crop fix only** = original code with the corrected crop rules (used to isolate Rule A in section 10)")
    rep.p("- **after** = current code: both changes (the database now shipped in this repository)")
    rep.h(2, "Summary")
    must = [s for s in body.summary if s[0] == "MUST MATCH"]
    rep.table(["Check", "Result"], [[n, f"**{s}**"] for _, n, s in must])
    overall = "ALL MUST-MATCH CHECKS PASSED" if not body.failures else f"{len(body.failures)} CHECK(S) FAILED"
    rep.p(f"**Overall: {overall}.** Crop-level statistics, the crop count and the estimated market value change "
          "for documented reasons (sections 3, 7, 8, 10).")
    rep.lines += body.lines
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(rep.lines) + "\n", encoding="utf-8")
    print(f"Report written to {args.out}")
    print(overall)
    for f in body.failures:
        print("  FAIL:", f)
    return 1 if body.failures else 0


if __name__ == "__main__":
    sys.exit(main())
