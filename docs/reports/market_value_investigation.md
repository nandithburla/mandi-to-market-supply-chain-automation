# Market Value Investigation: one arrival matched to several prices

Generated: 2026-11-25 20:46 UTC by `app/backend/scripts/investigate_market_value.py` (read-only; nothing was changed).

Analysed database: the build with corrected crop labels and the ORIGINAL market-value join, i.e. the state before Rule A (`rebuild_and_validate.sh` → `cropfix`).

`market_value` = `arrivals_features` LEFT JOIN `price_features` on (mandi_id, crop, date), then `estimated_market_value = quantity_quintal x modal_price`.

## 1. The size of the problem

| Measure | Value |
|---|---|
| Arrival rows (analytics table) | 19,996 |
| market_value rows | 20,092 |
| Extra rows | **96** |
| Arrivals that match at least one price | 1,808 |
| Arrivals that match MORE than one price | 93 |
| Extra rows explained by those multiple matches | 96 (= all of them) |

| Price records matched by one arrival | Arrival rows |
|---|---|
| 0 | 18,188 |
| 1 | 1,715 |
| 2 | 91 |
| 3 | 1 |
| 4 | 1 |

## 2. What the duplicate price records are

| Measure | Value |
|---|---|
| Raw price records / unique record_ids | 12,000 / 12,000 |
| Distinct (mandi, crop, date) price keys | 8,777 |
| Keys with more than one price record | 402 |
| ...each record in a key has its own record_id | yes |
| ...keys where all modal prices are identical (true duplicates) | 1 |
| ...keys where the modal prices differ | 401 |
| ...average gap between highest and lowest price in a key | ₹299.61 (7.61% of the price) |
| ...largest gap | ₹1,560.17 |
| ...keys mixing two raw spellings (e.g. Kanak + Wheat) | 331 |
| ...keys whose records disagree on district | 380 |
| Price rows (with a mandi and a known district) whose district matches the mandi master | 419 of 8,612 (4.9%) |
| Different districts each mandi appears under in price data (median) | 14 |

District on a price record is effectively random in this dataset (it rarely matches the mandi's own district), so a district disagreement does not mean the records come from different markets, and district cannot be used to choose between them.

| Price records per key | Keys |
|---|---|
| 1 | 8,375 |
| 2 | 386 |
| 3 | 14 |
| 4 | 2 |

Examples:

| price_id | mandi_id | crop_name | crop | price_date | district | min_price | max_price | modal_price | msp_per_quintal |
|---|---|---|---|---|---|---|---|---|---|
| PR000516 | MANDI001 | Basmati | Basmati | 2026-02-06 00:00:00 | Moga | 2013.86 | 2409.01 | 2211.43 | nan |
| PR006262 | MANDI001 | Basmati | Basmati | 2026-02-06 00:00:00 | Bathinda | 1990.58 | 2106.74 | 2048.66 | 2183.0 |
| PR005915 | MANDI001 | Maize | Maize | 2026-03-29 00:00:00 | Patiala | 2138.23 | nan | 2363.0 | 2090.0 |
| PR011742 | MANDI001 | Corn | Maize | 2026-03-29 00:00:00 | Moga | 2093.0 | 2204.51 | 2149.0 | 2090.0 |
| PR001501 | MANDI001 | धान | Rice | 2026-01-22 00:00:00 | Amritsar | 1865.63 | 1992.61 | 1929.12 | nan |
| PR005113 | MANDI001 | Chawal | Rice | 2026-01-22 00:00:00 | Ludhiana | 2051.58 | 2221.0 | 2136.07 | nan |
| PR002618 | MANDI001 | paddy | Rice | 2026-02-05 00:00:00 | Ambala | 2188.59 | 2483.29 | 2336.0 | nan |
| PR009761 | MANDI001 | paddy | Rice | 2026-02-05 00:00:00 | Ludhiana | 2216.37 | 2444.96 | 2330.67 | 2183.0 |
| PR000890 | MANDI001 | Dhaan | Rice | 2026-05-22 00:00:00 | Moga | 2140.01 | 2594.15 | 2367.08 | 2183.0 |

## 3. Before vs after the crop-name correction

| Measure | Before (original labels) | After (corrected labels) |
|---|---|---|
| Keys with more than one price record | 335 | 402 |
| Extra market_value rows | 70 | 96 |
| Keys mixing raw spellings | 261 | 331 |

The problem existed in the original pipeline. Merging spellings exposes more of it, because e.g. a 'Kanak' and a 'Wheat' price for the same mandi and day are now recognised as the same crop.

## 4. Candidate business rules and their effect

| Rule | Total estimated market value | vs current | Comment |
|---|---|---|---|
| Current: one row per matching price (many-to-many) | ₹1,808,880,385.69 | +0.00% | arrivals on multi-price keys are counted 2-3 times |
| A. Average the modal prices per (mandi, crop, date), then join | ₹1,709,974,199.00 | -5.47% | **proposed** |
| B. Median modal price per key, then join | ₹1,709,985,824.55 | -5.47% | same as A when a key has 2 records |
| C. Keep the first price record (lowest record_id) | ₹1,709,516,401.97 | -5.49% | arbitrary - discards real observations |

Only 9.08% of arrival quantity has a same-day price at all, so every option values only that part of the arrivals (unchanged by any option).

## 5. Conclusion

- Every extra row comes from arrivals whose (mandi, crop, date) has more than one price record.
- Those price records are **separate observations**, not copy-paste duplicates: each has its own record_id and, in most keys, a different modal price. Price records have no variety, grade or session field (arrival records have a variety, but prices cannot be linked to it), and their district is unreliable, so no price record can be matched to a specific arrival lot.
- A mandi's modal price is a single representative price per commodity per day, and an arrival lot is sold once. So the correct relationship is **many arrivals → one price per (mandi, crop, date)**: aggregate the price observations first, then join. De-duplication alone (rule C) would throw away real observations; the current many-to-many join counts the same quantity several times.
- **Correction (Rule A, approved and applied):** `feature_engineering.build_market_value` now averages modal price (and recomputes MSP gap / below-MSP from that average) per (mandi, crop, date) before the LEFT JOIN; tests assert one market-value row per arrival. Before/after figures: `database_validation.md`, section 10.

