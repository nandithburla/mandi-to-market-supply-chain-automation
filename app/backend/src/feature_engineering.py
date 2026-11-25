"""
Feature engineering layer.

Builds the analytical (denormalized-for-analysis) feature tables that
sit on top of the cleaned relational tables: arrivals enriched with
Mandi geography, price enriched with MSP gap metrics, and a daily
weather aggregate usable for correlation analysis.
"""

import logging

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


def build_arrivals_features(arrivals: pd.DataFrame, mandi_master: pd.DataFrame) -> pd.DataFrame:
    """Join arrivals to Mandi master data (district/state) and drop rows
    with unusable core fields (no mandi, no crop, no valid date, or
    negative/zero quantity) from the ANALYTICAL table only - the
    cleaned raw table on disk is left untouched for auditability.
    """
    merged = arrivals.merge(
        mandi_master[["mandi_id", "mandi_name", "district", "state"]],
        on="mandi_id", how="left",
    )
    usable = (
        merged["crop"].notna()
        & merged["arrival_date"].notna()
        & merged["quantity_quintal"].notna()
        & (merged["quantity_quintal"] > 0)
    )
    logger.info("arrivals_features: %s/%s rows usable for analytics", usable.sum(), len(merged))
    return merged.loc[usable].reset_index(drop=True)


def build_price_features(prices: pd.DataFrame) -> pd.DataFrame:
    """Filter to usable price rows. MSP gap metrics were already computed
    per-row in cleaning.clean_prices()."""
    usable = prices["modal_price"].notna() & prices["price_date"].notna()
    logger.info("price_features: %s/%s rows usable for analytics", usable.sum(), len(prices))
    return prices.loc[usable].reset_index(drop=True)


def build_weather_daily(weather: pd.DataFrame) -> pd.DataFrame:
    """Aggregate cleaned weather readings to one row per calendar date
    (Asia/Kolkata) for correlation with arrivals/prices.
    """
    out = weather.copy()
    out["date"] = out["timestamp_ist"].dt.date
    daily = (
        out.dropna(subset=["date"])
        .groupby("date")
        .agg(
            avg_temperature_c=("temperature_c", "mean"),
            total_rainfall_mm=("rainfall_mm", "sum"),
            avg_humidity_pct=("humidity_percent", "mean"),
            sensor_reading_count=("sensor_id", "count"),
        )
        .reset_index()
    )
    daily["date"] = pd.to_datetime(daily["date"])
    return daily


PRICE_KEY = ["mandi_id", "crop", "price_date"]


def average_daily_prices(price_features: pd.DataFrame) -> pd.DataFrame:
    """One representative price per (mandi, crop, date): the average of all modal-price
    records reported for that key.

    A key can have several price records (separate reports with their own record_id and
    usually different prices). Nothing in the data links a record to a particular arrival
    lot, so they are averaged - see docs/reports/market_value_investigation.md (Rule A).
    MSP gap and below-MSP are recomputed from the averaged price.
    """
    daily = (
        price_features.groupby(PRICE_KEY, dropna=True)
        .agg(modal_price=("modal_price", "mean"),
             msp_per_quintal=("msp_per_quintal", "mean"),
             price_records_averaged=("modal_price", "size"))
        .reset_index()
    )
    daily["msp_gap"] = daily["modal_price"] - daily["msp_per_quintal"]
    daily["msp_gap_pct"] = np.where(
        daily["msp_per_quintal"].notna() & (daily["msp_per_quintal"] != 0),
        daily["msp_gap"] / daily["msp_per_quintal"] * 100,
        np.nan,
    )
    daily["below_msp"] = daily["msp_gap"] < 0
    return daily


def build_market_value(arrivals_features: pd.DataFrame, price_features: pd.DataFrame) -> pd.DataFrame:
    """Estimate the market value of arrivals from the average recorded price.

    Estimated Market Value = Quantity (Quintal) x average Modal Price (per Quintal) of the
    same mandi, crop and day.

    Rule A: price records are first averaged to ONE price per (mandi, crop, date), then joined,
    so every arrival appears exactly once and is valued exactly once (many arrivals -> one price).
    The original pipeline joined every price record, which repeated arrivals on days with
    several price reports and counted their quantity more than once.

    This is an ESTIMATE based on recorded prices, not transaction revenue. Arrivals with no
    same-day price for their mandi and crop keep a NaN value (never guessed); the coverage is
    reported alongside the total (kpis.market_value_coverage_pct).
    """
    daily = average_daily_prices(price_features).rename(columns={"price_date": "arrival_date"})
    price_cols = ["modal_price", "msp_per_quintal", "msp_gap", "msp_gap_pct", "below_msp", "price_records_averaged"]
    merged = arrivals_features.merge(
        daily[["mandi_id", "crop", "arrival_date"] + price_cols],
        on=["mandi_id", "crop", "arrival_date"], how="left",
        validate="many_to_one",   # raises if a key ever has more than one price after averaging
    )
    if len(merged) != len(arrivals_features):
        raise ValueError("market_value must have exactly one row per arrival")
    merged["estimated_market_value"] = merged["quantity_quintal"] * merged["modal_price"]
    matched = merged["modal_price"].notna()
    logger.info("market_value: %s/%s arrivals have a same-day price (%.2f%% of quantity)",
                int(matched.sum()), len(merged),
                merged.loc[matched, "quantity_quintal"].sum() / merged["quantity_quintal"].sum() * 100)
    return merged
