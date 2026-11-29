# Database Rebuild Validation Report

Generated: 2026-11-28 22:32 UTC by `app/backend/scripts/compare_databases.py`

**Changes validated:**
1. Crop-name normalisation merges Kanak→Wheat, Makki→Maize, Narma→Cotton, Dhaan→Rice, चावल→Rice, and moves Ganne from Wheat to Sugarcane (sections 3–9).
2. Market value (Rule A): price records are averaged per (mandi, crop, date) before joining to arrivals, so each arrival is valued exactly once; the per-mandi view joins on `arrival_id` (section 10).
3. Risk bands are continuous (Low 0–30, Medium >30–60, High >60–80, Critical >80–100); risk *scores* are unchanged (section 8).

- **before** = rebuilt from `data/raw` with the original code and rules (proven identical to the original repository's database in section 2)
- **crop fix only** = original code with the corrected crop rules (used to isolate Rule A in section 10)
- **after** = current code: both changes (the database now shipped in this repository)

## Summary

| Check | Result |
|---|---|
| Raw files byte-identical to the original repository | **PASS** |
| Original-rules rebuild reproduces the committed database | **PASS** |
| Base tables keep the same number of rows (no records added or dropped) | **PASS** |
| Only the `crop` label changed in base tables | **PASS** |
| Overall per-row measurements unchanged | **PASS** |
| Mandi, weather, transport and legacy msp tables identical | **PASS** |
| Crop totals reconcile exactly with re-grouped raw rows | **PASS** |
| Mandi risk scores unchanged | **PASS** |
| Cleaning removals identical and fully explained by duplicates | **PASS** |
| Rule A changes only market_value and the per-mandi view | **PASS** |
| Each arrival appears and is valued exactly once (table and per-mandi view) | **PASS** |

**Overall: ALL MUST-MATCH CHECKS PASSED.** Crop-level statistics, the crop count and the estimated market value change for documented reasons (sections 3, 7, 8, 10).

## 1. Raw datasets preserved

| File | Bytes | SHA-256 (first 16) | vs original repository |
|---|---|---|---|
| `track3_dataset_notes.txt` | 3,435 | `5b26928b3ed10a3e…` | identical |
| `track3_mandi_arrivals.csv` | 1,594,080 | `3ab25a8dbeb71226…` | identical |
| `track3_mandi_master.csv` | 3,088 | `8ff9be58dda3dfb2…` | identical |
| `track3_price_and_msp.json` | 3,086,025 | `585ba8a917a878f3…` | identical |
| `track3_transport_logistics.csv` | 1,019,169 | `43f4a56a86f2893d…` | identical |
| `track3_weather_sensors.xlsx` | 647,267 | `b809dce1174da87d…` | identical |

**PASS** — the six original raw files are unchanged; full checksums are in `app/backend/data/raw/CHECKSUMS.sha256`.

## 2. Reproducibility: original rules rebuild = committed database

Rebuilding from `data/raw` with the **original** crop rules must reproduce the database that was committed in the original repository. This proves the pipeline is deterministic, so every difference in section 4 onward is caused by the crop-name correction alone.

| Table / view | Type | Rows | Content |
|---|---|---|---|
| `arrivals_clean` | table | 25,000 | identical to 12 significant digits ¹ |
| `arrivals_features` | table | 19,996 | identical to 12 significant digits ¹ |
| `mandis` | table | 57 | identical |
| `market_value` | table | 20,066 | identical to 12 significant digits ¹ |
| `msp` | table | 7 | identical |
| `msp_reference` | table | 12 | identical |
| `price_features` | table | 10,258 | identical |
| `prices_clean` | table | 12,000 | identical |
| `transport_clean` | table | 10,000 | identical |
| `vw_daily_arrivals` | view | 18,347 | identical |
| `vw_daily_prices` | view | 9,676 | identical |
| `vw_mandi_performance` | view | 57 | identical |
| `vw_msp_comparison` | view | 7,374 | identical |
| `vw_weather_arrival_relationship` | view | 276 | identical |
| `weather_clean` | table | 15,000 | identical |
| `weather_daily` | table | 274 | identical |

**PASS**

¹ **Floating-point noise disclosed.** These values differ only in the last binary digit (about 1 part in 10¹⁶). Cause: the original database was produced with an older pandas; pandas 3.1's CSV parser rounds a few decimal strings to the neighbouring float, and SQL SUM can add the same numbers in a different order. No value differs at 12 significant digits:
- `arrivals_clean`: `arrival_quantity` 642 cells (e.g. `arrivals_clean.arrival_quantity`: np.float64(3.837) vs np.float64(3.8369999999999997))
- `arrivals_features`: `arrival_quantity` 642 cells (e.g. `arrivals_features.arrival_quantity`: np.float64(3.837) vs np.float64(3.8369999999999997))
- `market_value`: `arrival_quantity` 646 cells (e.g. `market_value.arrival_quantity`: np.float64(3.837) vs np.float64(3.8369999999999997))

## 3. Row counts: before vs after

| Table / view | Before | After | Δ | Status |
|---|---|---|---|---|
| `arrivals_clean` | 25,000 | 25,000 | 0 | unchanged |
| `arrivals_features` | 19,996 | 19,996 | 0 | unchanged |
| `mandis` | 57 | 57 | 0 | unchanged |
| `market_value` | 20,066 | 19,996 | -70 | expected — see explanation below |
| `msp` | 7 | 7 | 0 | unchanged |
| `msp_reference` | 12 | 7 | -5 | expected — see explanation below |
| `price_features` | 10,258 | 10,258 | 0 | unchanged |
| `prices_clean` | 12,000 | 12,000 | 0 | unchanged |
| `transport_clean` | 10,000 | 10,000 | 0 | unchanged |
| `vw_daily_arrivals` | 18,347 | 18,017 | -330 | expected — see explanation below |
| `vw_daily_prices` | 9,676 | 9,565 | -111 | expected — see explanation below |
| `vw_mandi_performance` | 57 | 57 | 0 | unchanged |
| `vw_msp_comparison` | 7,374 | 7,374 | 0 | unchanged |
| `vw_weather_arrival_relationship` | 276 | 276 | 0 | unchanged |
| `weather_clean` | 15,000 | 15,000 | 0 | unchanged |
| `weather_daily` | 274 | 274 | 0 | unchanged |

**PASS** — no record was added to or removed from any base table. Row-count changes are only in tables/views that are *grouped or joined by crop*:
- `msp_reference` has one row per crop label, so merging local names reduces it to the canonical crops.
- `vw_daily_arrivals` and `vw_daily_prices` group by (date, mandi, crop): rows that were split across two labels for the same crop are now one group.
- `market_value`: the original pipeline joined every price record to every arrival with the same (mandi, crop, date), repeating arrivals on days with several price reports (19,996 arrivals → 20,066 rows). Rule A averages price records per (mandi, crop, date) first, so it now has exactly one row per arrival (19,996). Section 10 isolates this change.

## 4. Exactly what changed inside the base tables

Rows are compared one-to-one (same order, same IDs). The only column allowed to change is `crop`.

| Table | Columns with differences | Result |
|---|---|---|
| `arrivals_clean` | `crop`: 3,799 cells | only `crop` |
| `prices_clean` | `crop`: 1,859 cells | only `crop` |
| `arrivals_features` | `crop`: 3,017 cells | only `crop` |
| `price_features` | `crop`: 1,598 cells | only `crop` |

**PASS**

Re-labelled rows (raw spelling → old canonical → new canonical):

| Table | Raw value | Before | After | Rows |
|---|---|---|---|---|
| `arrivals_clean` | Dhaan | Dhaan | Rice | 457 |
| `arrivals_clean` | Ganne | Wheat | Sugarcane | 758 |
| `arrivals_clean` | Kanak | Kanak | Wheat | 603 |
| `arrivals_clean` | Makki | Makki | Maize | 633 |
| `arrivals_clean` | Narma | Narma | Cotton | 820 |
| `arrivals_clean` | चावल | चावल | Rice | 528 |
| `prices_clean` | Dhaan | Dhaan | Rice | 271 |
| `prices_clean` | Ganne | Wheat | Sugarcane | 359 |
| `prices_clean` | Kanak | Kanak | Wheat | 266 |
| `prices_clean` | Makki | Makki | Maize | 326 |
| `prices_clean` | Narma | Narma | Cotton | 412 |
| `prices_clean` | चावल | चावल | Rice | 225 |


## 5. Per-row measurements that must not change

Quantities, prices, MSP values and MSP gaps are stored per row and come straight from the raw data, so re-labelling a crop cannot change them. Overall totals over **all** rows must stay the same.

| Measurement (all crops combined) | Before | After | Result |
|---|---|---|---|
| Arrivals (clean) — total quintals | 4,965,316.70 | 4,965,316.70 | unchanged |
| Arrivals (clean) — rows with missing quantity | 5,004 | 5,004 | unchanged |
| Arrivals (analytics) — total quintals | 4,965,316.70 | 4,965,316.70 | unchanged |
| Prices — sum of modal prices | 39,028,657.72 | 39,028,657.72 | unchanged |
| Prices — rows with an MSP value | 8,633 | 8,633 | unchanged |
| Prices — rows below MSP (all crops) | 2,938 | 2,938 | unchanged |
| Prices — average MSP gap (all crops) | 84.57 | 84.57 | unchanged |
| Prices (analytics) — rows below MSP | 2,938 | 2,938 | unchanged |

**PASS** — these totals are *expected* to be equal because they are sums over every row. Crop-level figures **do** change; see section 7.

### Crop-independent tables and views

| Table / view | Rows | Content before vs after |
|---|---|---|
| `mandis` | 57 | identical |
| `weather_clean` | 15,000 | identical |
| `weather_daily` | 274 | identical |
| `transport_clean` | 10,000 | identical |
| `msp` | 7 | identical |
| `vw_weather_arrival_relationship` | 276 | identical to 12 significant digits (SUM order) |

**PASS**

## 6. Reconciliation: new crop totals are exactly the old totals re-grouped

For every crop, the new row count and total quantity must equal the old rows re-grouped by the corrected mapping of their **raw** spelling (e.g. new Wheat = old Wheat − Ganne rows + Kanak rows).

| Table | Crop | Expected rows | Actual rows | Expected total | Actual total | Result |
|---|---|---|---|---|---|---|
| `arrivals_clean` | Basmati | 520 | 520 | 106,596.98 | 106,596.98 | exact |
| `arrivals_clean` | Cotton | 4,110 | 4,110 | 814,558.84 | 814,558.84 | exact |
| `arrivals_clean` | Maize | 4,155 | 4,155 | 819,360.31 | 819,360.31 | exact |
| `arrivals_clean` | Mustard | 4,209 | 4,209 | 855,576.42 | 855,576.42 | exact |
| `arrivals_clean` | Rice | 3,561 | 3,561 | 691,564.26 | 691,564.26 | exact |
| `arrivals_clean` | Sugarcane | 4,161 | 4,161 | 836,580.84 | 836,580.84 | exact |
| `arrivals_clean` | Wheat | 4,284 | 4,284 | 841,079.05 | 841,079.05 | exact |
| `prices_clean` | Basmati | 256 | 256 | 490,571.59 | 490,571.59 | exact |
| `prices_clean` | Cotton | 1,996 | 1,996 | 11,549,161.92 | 11,549,161.92 | exact |
| `prices_clean` | Maize | 2,064 | 2,064 | 3,771,053.29 | 3,771,053.29 | exact |
| `prices_clean` | Mustard | 2,011 | 2,011 | 9,996,636.28 | 9,996,636.28 | exact |
| `prices_clean` | Rice | 1,676 | 1,676 | 3,188,710.17 | 3,188,710.17 | exact |
| `prices_clean` | Sugarcane | 2,014 | 2,014 | 6,074,785.90 | 6,074,785.90 | exact |
| `prices_clean` | Wheat | 1,983 | 1,983 | 3,957,738.57 | 3,957,738.57 | exact |

(Totals: quintals for arrivals, sum of modal prices for prices.)
**PASS**

## 7. Crop-level statistics (legitimately changed)

These figures are expected to change. They are reported, not forced to match. Source: the analytics tables the dashboard uses (`arrivals_features`, `price_features`).

| Crop | Metric | Before | After |
|---|---|---|---|
| Cotton | arrival_rows | 2,654 | 3,311 |
| Cotton | arrival_qtl | 651,588 | 814,559 |
| Cotton | price_rows | 1,352 | 1,708 |
| Cotton | avg_modal_price | 6,758.45 | 6,761.80 |
| Cotton | below_msp | 394 | 476 |
| Cotton | pct_below_msp | 40.37 | 39.24 |
| Cotton | price_volatility | 450.36 | 451.93 |
| Dhaan | arrival_rows | 358 | — (merged away) |
| Dhaan | arrival_qtl | 86,935 | — (merged away) |
| Dhaan | price_rows | 230 | — (merged away) |
| Dhaan | avg_modal_price | 2,221.29 | — (merged away) |
| Dhaan | avg_msp | 2,183.00 | — (merged away) |
| Dhaan | below_msp | 70 | — (merged away) |
| Dhaan | pct_below_msp | 43.75 | — (merged away) |
| Dhaan | price_volatility | 154.78 | — (merged away) |
| Kanak | arrival_rows | 478 | — (merged away) |
| Kanak | arrival_qtl | 116,322 | — (merged away) |
| Kanak | price_rows | 229 | — (merged away) |
| Kanak | avg_modal_price | 2,307.27 | — (merged away) |
| Kanak | avg_msp | 2,275.00 | — (merged away) |
| Kanak | below_msp | 76 | — (merged away) |
| Kanak | pct_below_msp | 43.93 | — (merged away) |
| Kanak | price_volatility | 157.23 | — (merged away) |
| Maize | arrival_rows | 2,802 | 3,295 |
| Maize | arrival_qtl | 697,725 | 819,360 |
| Maize | price_rows | 1,476 | 1,767 |
| Maize | avg_modal_price | 2,133.37 | 2,134.16 |
| Maize | below_msp | 433 | 525 |
| Maize | pct_below_msp | 40.66 | 40.98 |
| Maize | price_volatility | 140.50 | 140.73 |
| Makki | arrival_rows | 493 | — (merged away) |
| Makki | arrival_qtl | 121,635 | — (merged away) |
| Makki | price_rows | 291 | — (merged away) |
| Makki | avg_modal_price | 2,138.17 | — (merged away) |
| Makki | avg_msp | 2,090.00 | — (merged away) |
| Makki | below_msp | 92 | — (merged away) |
| Makki | pct_below_msp | 42.59 | — (merged away) |
| Makki | price_volatility | 142.07 | — (merged away) |
| Narma | arrival_rows | 657 | — (merged away) |
| Narma | arrival_qtl | 162,970 | — (merged away) |
| Narma | price_rows | 356 | — (merged away) |
| Narma | avg_modal_price | 6,774.53 | — (merged away) |
| Narma | avg_msp | 6,620.00 | — (merged away) |
| Narma | below_msp | 82 | — (merged away) |
| Narma | pct_below_msp | 34.60 | — (merged away) |
| Narma | price_volatility | 458.27 | — (merged away) |
| Rice | arrival_rows | 2,067 | 2,834 |
| Rice | arrival_qtl | 503,091 | 691,564 |
| Rice | price_rows | 1,013 | 1,431 |
| Rice | avg_modal_price | 2,227.53 | 2,228.31 |
| Rice | below_msp | 299 | 410 |
| Rice | pct_below_msp | 39.34 | 39.05 |
| Rice | price_volatility | 148.92 | 150.04 |
| Sugarcane | arrival_rows | 2,713 | 3,335 |
| Sugarcane | arrival_qtl | 677,332 | 836,581 |
| Sugarcane | price_rows | 1,393 | 1,697 |
| Sugarcane | avg_modal_price | 3,575.42 | 3,579.72 |
| Sugarcane | below_msp | 380 | 462 |
| Sugarcane | pct_below_msp | 38.85 | 38.63 |
| Sugarcane | price_volatility | 230.08 | 230.63 |
| Wheat | arrival_rows | 3,557 | 3,413 |
| Wheat | arrival_qtl | 884,006 | 841,079 |
| Wheat | price_rows | 1,783 | 1,708 |
| Wheat | avg_modal_price | 2,537.08 | 2,317.18 |
| Wheat | avg_msp | 2,485.11 | 2,275.00 |
| Wheat | below_msp | 524 | 518 |
| Wheat | pct_below_msp | 41.23 | 42.25 |
| Wheat | price_volatility | 510.75 | 154.05 |
| चावल | arrival_rows | 409 | — (merged away) |
| चावल | arrival_qtl | 101,539 | — (merged away) |
| चावल | price_rows | 188 | — (merged away) |
| चावल | avg_modal_price | 2,241.08 | — (merged away) |
| चावल | avg_msp | 2,183.00 | — (merged away) |
| चावल | below_msp | 41 | — (merged away) |
| चावल | pct_below_msp | 31.54 | — (merged away) |
| चावल | price_volatility | 150.23 | — (merged away) |

Why they change:
- **Wheat** loses the 'Ganne' rows (sugarcane, MSP ₹3,500) and gains 'Kanak' rows. Its average modal price falls to a realistic wheat level and its average MSP becomes the wheat MSP.
- **Sugarcane** gains the 'Ganne' rows; **Maize/Cotton/Rice** absorb Makki/Narma/Dhaan+चावल.
- The labels **Kanak, Makki, Narma, Dhaan, चावल** disappear as separate crops (12 → 7 crops).
- Per-crop below-MSP **counts** change only because rows moved between crops; each row's own below-MSP flag is unchanged (section 5).

## 8. Dashboard KPIs (all data, no filters)

| KPI | Before | After | Result |
|---|---|---|---|
| Total arrivals (qtl) | 4,965,316.70 | 4,965,316.70 | unchanged |
| Total estimated market value (₹) | 1,467,876,624.41 | 1,709,974,199.00 | changed — crop fix lets more arrivals find a same-day price (up); Rule A values each arrival once at the average price (down) - see section 10 |
| Average modal price (₹/qtl) | 3,804.70 | 3,804.70 | unchanged |
| Average MSP (₹/qtl) | 3,709.09 | 3,709.09 | unchanged |
| Average MSP gap (₹/qtl) | 84.57 | 84.57 | unchanged |
| Average MSP gap (%) | 2.21 | 2.21 | unchanged |
| % of price records below MSP | 39.84 | 39.84 | unchanged |
| Active mandis | 57 | 57 | unchanged |
| Active crops | 12 | 7 | changed — local names merged into canonical crops |
| Arrival growth rate (%) | -46.09 | -46.09 | unchanged |
| Price volatility (₹, std dev) | 1,859.54 | 1,859.54 | unchanged |
| market_value rows | 20,066 | 19,996 | changed — Rule A: exactly one row per arrival (no repeated arrivals) |
| market_value rows with a matched price | 1,512 | 1,808 | changed — crop fix: more arrivals match a price; Rule A: each counted once |
| Price match rate (%) | 7.54 | 9.04 | changed — share of market_value rows with a price: crop fix matches more arrivals; after Rule A it is per arrival (9.04% of arrivals, 9.08% of quantity - section 10) |

Repeated arrivals in `market_value`: 70 before → 0 after (Rule A). The estimated market value is labelled in the API and dashboard as an estimate from average recorded same-day prices (not transaction revenue) and is shown with its coverage (section 10).

### Mandi risk scores (Risk page)

Risk score inputs are computed **per mandi across all crops** (MSP pressure from each row's own MSP gap, price volatility, arrival variability). Re-labelling crops does not change any of them, so risk scores are expected to be identical: max change = **0.0000** points across 57 mandis; risk-category changes: **0**.
**PASS**

## 9. Rows removed by cleaning (pre-existing rules, unchanged)

The original pipeline removes duplicate records **before** crop names are normalised. Those rules were not modified; the counts below are re-verified directly from the raw files.

| Dataset | Raw rows | Cleaned (before) | Cleaned (after) | Removed | Duplicates found in raw | Reason | Result |
|---|---|---|---|---|---|---|---|
| mandi_master | 60 | 57 | 57 | 3 | 3 | duplicate mandi_id after normalising (MANDI-001 = mandi_001 …) | match |
| arrivals | 25,750 | 25,000 | 25,000 | 750 | 750 | exact duplicate rows (double export) | match |
| prices | 12,000 | 12,000 | 12,000 | 0 | 0 | — | match |
| weather | 15,000 | 15,000 | 15,000 | 0 | 0 | — (exact-duplicate rule found none) | match |
| transport | 10,400 | 10,000 | 10,000 | 400 | 400 | duplicate trip_id | match |

**PASS**

Note: the pipeline's printed TOTAL line also counts the small `msp_reference` lookup table, so it shows 1,141 removed before and 1,146 after. The difference (5) is only `msp_reference` shrinking from one row per crop *label* to one row per *canonical crop*. No data rows were removed.

## 10. Market value: Rule A (average prices per mandi, crop and date before joining)

Isolated comparison: **crop fix only** (original market-value code) vs **after** (crop fix + Rule A). Both use the same corrected crop labels, so every difference here is caused by Rule A alone. Evidence for the rule: `docs/reports/market_value_investigation.md`.

Tables/views that differ: `market_value`, `vw_mandi_performance`.
**PASS** — raw data, cleaned tables, prices, arrivals, weather, transport, risk inputs and all other views are identical.


| Measure | Crop fix only (old join) | After Rule A | Why |
|---|---|---|---|
| Arrival rows | 19,996 | 19,996 | unchanged |
| market_value rows | 20,092 | 19,996 | one row per arrival |
| Rows that repeat an arrival | 96 | 0 | no arrival repeated |
| Quantity inside market_value (qtl) | 4,989,594.01 | 4,965,316.70 | now equals total arrivals 4,965,316.70 |
| Rows carrying a price | 1,904 | 1,808 | repeated arrivals removed |
| Distinct arrivals with a same-day price | 1,808 | 1,808 | same arrivals - Rule A only stops counting them twice |
| Total estimated market value (₹) | 1,808,880,385.69 | 1,709,974,199.00 | -5.47% - quantity valued once, at the average price |
| Share of arrival quantity with a same-day price | 9.08% | 9.08% | data coverage limit, unchanged by Rule A |
| Per-mandi view: sum of arrival totals (qtl) | 6,051,261.19 | 4,965,316.70 | old view join repeated arrivals; now equals total arrivals |

**PASS**
The old per-mandi view (`vw_mandi_performance`) joined arrivals back to `market_value` on (mandi, date, crop), so each arrival was repeated once per arrival sharing its day: its arrival totals summed to 6,051,261.19 qtl instead of 4,965,316.70 (+21.87%). It now joins on `arrival_id` and also reports each mandi's total estimated value and price coverage.

Per-mandi estimated value changed for 44 of 57 mandis (only those with multi-price days); the five largest changes:

| Mandi | Before (₹) | After (₹) | Change |
|---|---|---|---|
| Ludhiana Grain Market | 41,324,169.43 | 33,975,496.56 | -17.78% |
| Durg Market | 47,886,413.71 | 41,509,279.23 | -13.32% |
| Dindigul APMC | 43,054,424.20 | 37,444,168.38 | -13.03% |
| Orai Market | 48,226,573.98 | 42,676,311.60 | -11.51% |
| Khandwa Grain Market | 32,968,812.23 | 27,983,013.07 | -15.12% |

**Coverage limitation:** only 9.08% of arrival quantity has a same-day price for its mandi and crop, so the estimated market value covers only that part of the arrivals. It is labelled in the API (`market_value_coverage_pct`, `market_value_basis`) and on the dashboard card as an estimate from average recorded prices, not transaction revenue and not the whole market.
