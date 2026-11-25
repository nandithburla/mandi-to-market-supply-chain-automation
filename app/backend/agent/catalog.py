"""
Catalog of valid names, loaded from the database (not hard-coded).

Every crop, mandi, state, district and warehouse the assistant can talk about comes from
here, so a name that is not in the data can never be "recognised" by mistake.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from src import config


@dataclass(frozen=True)
class Mandi:
    mandi_id: str
    name: str
    district: str | None
    state: str | None
    mandi_type: str | None

    @property
    def city(self) -> str:
        """Name without the market-type suffix, e.g. 'Kochi APMC' -> 'kochi'."""
        words = [w for w in self.name.lower().split() if w not in {"mandi", "market", "apmc", "grain"}]
        return " ".join(words)


@dataclass(frozen=True)
class Catalog:
    crops: tuple[str, ...]
    crop_aliases: dict[str, str]          # lower-case alias -> canonical crop
    mandis: tuple[Mandi, ...]
    states: tuple[str, ...]
    districts: tuple[str, ...]
    warehouses: tuple[str, ...]
    date_min: date
    date_max: date

    def mandi_by_name(self, name: str) -> Mandi | None:
        key = name.strip().lower()
        return next((m for m in self.mandis if m.name.lower() == key), None)

    def canonical_crop(self, value: str | None) -> str | None:
        if not value:
            return None
        return self.crop_aliases.get(str(value).strip().lower())


def connect_readonly() -> sqlite3.Connection:
    """Read-only connection: the assistant can never modify the database."""
    return sqlite3.connect(f"file:{config.SQLITE_DB_PATH}?mode=ro", uri=True)


@lru_cache(maxsize=1)
def get_catalog() -> Catalog:
    conn = connect_readonly()
    try:
        crops = tuple(r[0] for r in conn.execute(
            "SELECT DISTINCT crop FROM arrivals_features WHERE crop IS NOT NULL ORDER BY crop"))
        mandis = tuple(
            Mandi(r[0], r[1], r[2], r[3], r[4]) for r in conn.execute(
                "SELECT mandi_id, mandi_name, district, state, mandi_type FROM mandis "
                "WHERE mandi_name IS NOT NULL ORDER BY mandi_name"))
        states = tuple(r[0] for r in conn.execute(
            "SELECT DISTINCT state FROM mandis WHERE state IS NOT NULL ORDER BY state"))
        districts = tuple(r[0] for r in conn.execute(
            "SELECT DISTINCT district FROM mandis WHERE district IS NOT NULL "
            "AND district <> 'Unknown District' ORDER BY district"))
        warehouses = tuple(r[0] for r in conn.execute(
            "SELECT DISTINCT destination_warehouse FROM transport_clean "
            "WHERE destination_warehouse IS NOT NULL ORDER BY 1"))
        dmin, dmax = conn.execute(
            "SELECT MIN(date(arrival_date)), MAX(date(arrival_date)) FROM arrivals_features").fetchone()
    finally:
        conn.close()

    aliases = {c.lower(): c for c in crops}
    for alias, canonical in config.CROP_CANONICAL_MAP.items():
        if canonical in crops:
            aliases[alias.lower()] = canonical
    # a few extra everyday English words farmers use
    for alias, canonical in {"cane": "Sugarcane", "paddy": "Rice", "corn": "Maize",
                             "rapeseed": "Mustard"}.items():
        if canonical in crops:
            aliases.setdefault(alias, canonical)

    return Catalog(
        crops=crops,
        crop_aliases=aliases,
        mandis=mandis,
        states=states,
        districts=districts,
        warehouses=warehouses,
        date_min=date.fromisoformat(dmin),
        date_max=date.fromisoformat(dmax),
    )


def reset_catalog() -> None:
    get_catalog.cache_clear()
