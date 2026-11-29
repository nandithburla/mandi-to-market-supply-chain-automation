"""Shared helpers for the assistant's database tools."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from agent.catalog import connect_readonly
from agent.entities import Entities


@dataclass
class ToolResult:
    intent: str
    rows: list[dict] = field(default_factory=list)   # returned to the UI as "data"
    facts: dict[str, Any] = field(default_factory=dict)  # key figures used by templates and the LLM
    filters: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)   # caveats the answer must mention
    chart_hint: dict | None = None
    empty: bool = False


def r2(x) -> float | None:
    """Round for display; None for missing values (keeps JSON clean)."""
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, 2)


def query(sql: str, params: list | tuple = ()) -> list[dict]:
    conn = connect_readonly()
    try:
        cur = conn.execute(sql, list(params))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
    finally:
        conn.close()


def query_df(sql: str, params: list | tuple = ()) -> pd.DataFrame:
    conn = connect_readonly()
    try:
        return pd.read_sql_query(sql, conn, params=list(params))
    finally:
        conn.close()


def where(ents: Entities, *, crop_col: str | None, mandi_col: str | None, state_col: str | None,
          date_col: str | None, district_col: str | None = None) -> tuple[str, list]:
    """Build a parameterised WHERE clause from the extracted entities."""
    parts, params = ["1=1"], []
    if crop_col and ents.crops:
        parts.append(f"{crop_col} IN ({','.join('?' * len(ents.crops))})")
        params += ents.crops
    if mandi_col and ents.mandis:
        parts.append(f"{mandi_col} IN ({','.join('?' * len(ents.mandis))})")
        params += [m.mandi_id for m in ents.mandis]
    if state_col and ents.states:
        parts.append(f"{state_col} IN ({','.join('?' * len(ents.states))})")
        params += ents.states
    if district_col and ents.district:
        parts.append(f"{district_col} = ?")
        params.append(ents.district)
    if date_col and ents.date_from:
        parts.append(f"date({date_col}) >= ?")
        params.append(ents.date_from.isoformat())
    if date_col and ents.date_to:
        parts.append(f"date({date_col}) <= ?")
        params.append(ents.date_to.isoformat())
    return " AND ".join(parts), params


def limit_of(ents: Entities, default: int = 10) -> int:
    return ents.top_n or default


def period_text(ents: Entities, catalog_min, catalog_max) -> str:
    """The period actually used, written for people: '1 January 2026 – 8 December 2026 (all data)'."""
    from agent.entities import fmt_date
    if ents.period_label:
        return ents.period_label
    return f"{fmt_date(catalog_min)} – {fmt_date(catalog_max)} (all data in the database)"


def unknown_mandi_result(intent: str, ents: Entities) -> ToolResult:
    """The user named a mandi that is not in the database: say so instead of answering about others."""
    res = ToolResult(intent=intent, filters=ents.to_filters(), empty=True)
    res.facts = {"unknown_mandi": ents.unknown_mandi, "suggestions": ents.mandi_suggestions}
    return res
