"""Data-integrity tests for the raw datasets and the rebuilt SQLite database."""

import hashlib
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402
from src import standardization as std  # noqa: E402

CANONICAL_CROPS = {"Basmati", "Cotton", "Maize", "Mustard", "Rice", "Sugarcane", "Wheat"}


@pytest.fixture(scope="module")
def db():
    conn = sqlite3.connect(f"file:{config.SQLITE_DB_PATH}?mode=ro", uri=True)
    yield conn
    conn.close()


def test_raw_files_match_recorded_checksums():
    sums = (config.DATA_RAW_DIR / "CHECKSUMS.sha256").read_text(encoding="utf-8").split("\n")
    entries = [line.split() for line in sums if line.strip()]
    assert len(entries) == 6
    for digest, name in entries:
        actual = hashlib.sha256((config.DATA_RAW_DIR / name).read_bytes()).hexdigest()
        assert actual == digest, f"raw file changed: {name}"


@pytest.mark.parametrize("raw, expected", [
    ("Kanak", "Wheat"), ("kanak", "Wheat"),
    ("Makki", "Maize"),
    ("Narma", "Cotton"),
    ("Dhaan", "Rice"), ("चावल", "Rice"), ("Chawal", "Rice"),
    ("Ganne", "Sugarcane"), ("Ganna", "Sugarcane"), ("गन्ना", "Sugarcane"),
    ("Gehun", "Wheat"), ("Basmati", "Basmati"),
])
def test_local_crop_names_are_merged(raw, expected):
    assert std.normalize_crop(raw) == expected


def test_database_contains_only_canonical_crops(db):
    for table in ["arrivals_clean", "prices_clean", "arrivals_features", "price_features", "market_value"]:
        crops = {r[0] for r in db.execute(f"SELECT DISTINCT crop FROM {table} WHERE crop IS NOT NULL")}
        assert crops == CANONICAL_CROPS, f"{table}: {sorted(crops)}"


def test_no_records_lost_in_rebuild(db):
    assert db.execute("SELECT COUNT(*) FROM arrivals_clean").fetchone()[0] == 25000
    assert db.execute("SELECT COUNT(*) FROM prices_clean").fetchone()[0] == 12000
    assert db.execute("SELECT COUNT(*) FROM weather_clean").fetchone()[0] == 15000
    assert db.execute("SELECT COUNT(*) FROM transport_clean").fetchone()[0] == 10000
    assert db.execute("SELECT COUNT(*) FROM mandis").fetchone()[0] == 57
    total = db.execute("SELECT SUM(quantity_quintal) FROM arrivals_clean").fetchone()[0]
    assert total == pytest.approx(4965316.70, abs=0.01)


def test_each_crop_has_a_single_msp(db):
    """Every price row of a crop carries the same MSP. Before the fix, 'Ganne' rows put
    Sugarcane's MSP (3,500) under Wheat (2,275), giving Wheat two MSP values."""
    rows = db.execute(
        "SELECT crop, COUNT(DISTINCT msp_per_quintal) FROM prices_clean "
        "WHERE msp_per_quintal IS NOT NULL GROUP BY crop").fetchall()
    assert {crop for crop, _ in rows} == CANONICAL_CROPS
    for crop, n in rows:
        assert n == 1, f"{crop} has {n} different MSP values"
    msp = dict(db.execute("SELECT crop, msp_per_quintal_reference FROM msp_reference").fetchall())
    assert msp["Wheat"] == 2275.0
    assert msp["Sugarcane"] == 3500.0
