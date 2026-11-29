"""
LLM steps:
  plan()    - the LLM chooses one tool + filters; the output is validated against the catalog.
  explain() - the LLM turns tool results into a short answer (then checked by grounding.check).
"""

from __future__ import annotations

import calendar
import json
import re
from dataclasses import dataclass, field
from datetime import date

from agent.catalog import Catalog
from agent.entities import Entities, apply_coverage
from agent.llm_client import LLMClient, LLMError
from agent.prompts import EXPLAINER_SYSTEM, EXPLAINER_USER, PLANNER_SYSTEM, PLANNER_USER
from agent.tools.base import ToolResult
from agent.tools.registry import DESCRIPTIONS, TOOLS

# Token budgets include the hidden "reasoning" tokens of reasoning models (all current free OpenRouter
# models reason first); too small a budget gives an empty answer (LLMError empty_response).
PLANNER_MAX_TOKENS = 600
EXPLAINER_MAX_TOKENS = 1200


@dataclass
class Plan:
    intent: str
    crops: list[str] = field(default_factory=list)
    mandis: list[str] = field(default_factory=list)
    states: list[str] = field(default_factory=list)
    warehouse: str | None = None
    month_from: str | None = None
    month_to: str | None = None
    top_n: int | None = None
    order: str | None = None
    below_msp: bool = False
    above_msp: bool = False
    forecast: bool = False


def parse_json_object(text: str) -> dict:
    """Extract the first JSON object from an LLM reply (handles ```json fences and extra prose)."""
    cleaned = re.sub(r"```(?:json)?", "", text or "", flags=re.IGNORECASE).strip()
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("no JSON object")
    depth = 0
    for i, ch in enumerate(cleaned[start:], start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(cleaned[start:i + 1])
    raise ValueError("unterminated JSON object")


def _as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _valid_month(v) -> str | None:
    if isinstance(v, str) and re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", v.strip()):
        return v.strip()
    return None


def validate_plan(raw: dict, catalog: Catalog) -> Plan:
    """Keep only values that exist in the catalog; anything else is dropped."""
    intent = str(raw.get("intent", "")).strip()
    if intent not in TOOLS:
        raise ValueError(f"invalid intent {intent!r}")
    crops = [c for c in (catalog.canonical_crop(x) for x in _as_list(raw.get("crops"))) if c]
    mandis = [m.name for m in (catalog.mandi_by_name(str(x)) for x in _as_list(raw.get("mandis"))) if m]
    states = [s for s in catalog.states if s.lower() in {str(x).lower() for x in _as_list(raw.get("states"))}]
    wh = raw.get("warehouse")
    warehouse = next((w for w in catalog.warehouses if isinstance(wh, str) and w.lower() == wh.strip().lower()), None)
    top_n = raw.get("top_n")
    top_n = int(top_n) if isinstance(top_n, (int, float)) and 1 <= int(top_n) <= 25 else None
    order = {"highest": "desc", "lowest": "asc"}.get(str(raw.get("order") or "").lower())
    return Plan(intent=intent, crops=list(dict.fromkeys(crops)), mandis=list(dict.fromkeys(mandis)), states=states,
                warehouse=warehouse, month_from=_valid_month(raw.get("month_from")),
                month_to=_valid_month(raw.get("month_to")), top_n=top_n, order=order,
                below_msp=raw.get("below_msp") is True, above_msp=raw.get("above_msp") is True,
                forecast=raw.get("forecast") is True)


def _hints(ents: Entities) -> str:
    return json.dumps(ents.to_filters(), ensure_ascii=False, default=str)


def plan(question: str, ents: Entities, catalog: Catalog, client: LLMClient) -> Plan:
    system = PLANNER_SYSTEM.format(
        tools="\n".join(f"- {k}: {v}" for k, v in DESCRIPTIONS.items()),
        crops=", ".join(catalog.crops), states=", ".join(catalog.states),
        warehouses=", ".join(catalog.warehouses), mandis=", ".join(m.name for m in catalog.mandis),
        date_min=catalog.date_min.isoformat(), date_max=catalog.date_max.isoformat())
    reply = client.complete([{"role": "system", "content": system},
                             {"role": "user", "content": PLANNER_USER.format(question=question, hints=_hints(ents))}],
                            max_tokens=PLANNER_MAX_TOKENS)
    try:
        return validate_plan(parse_json_object(reply), catalog)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise LLMError(f"invalid_plan:{type(exc).__name__}") from exc


def apply_plan(p: Plan, router_intent: str, ents: Entities, catalog: Catalog,
               keep_router: bool = False) -> tuple[str, Entities]:
    """Merge the LLM plan into the deterministic entities.

    Exact keyword matches win; the LLM fills in what keyword matching missed. If the LLM says
    'help' but the keywords clearly found a topic, or the keywords are certain (keep_router), the
    keyword intent is kept. A period the LLM adds is checked against the database coverage
    (never silently moved into the covered years).
    """
    if keep_router or p.intent == "help":
        intent = router_intent          # 'help' from the LLM never replaces the keyword result (incl. 'unsupported')
    else:
        intent = p.intent
    if not ents.crops and p.crops:
        ents.crops = p.crops
    if not ents.mandis and p.mandis:
        ents.mandis = [catalog.mandi_by_name(n) for n in p.mandis]
        ents.unknown_mandi, ents.mandi_suggestions = None, []
    if not ents.states and p.states:
        ents.states = p.states
    if not ents.warehouse and p.warehouse:
        ents.warehouse = p.warehouse
    if not ents.date_from and not ents.requested_label and p.month_from:
        y, m = map(int, p.month_from.split("-"))
        y2, m2 = map(int, (p.month_to or p.month_from).split("-"))
        label = (f"{calendar.month_name[m]} {y}" if (p.month_to in (None, p.month_from))
                 else f"{calendar.month_name[m]} {y} – {calendar.month_name[m2]} {y2}")
        apply_coverage(ents, catalog, date(y, m, 1), date(y2, m2, calendar.monthrange(y2, m2)[1]), label)
    ents.top_n = ents.top_n or p.top_n
    ents.order = ents.order or p.order
    ents.below_msp = ents.below_msp or p.below_msp
    ents.above_msp = ents.above_msp or p.above_msp
    ents.forecast = ents.forecast or p.forecast
    return intent, ents


def _compact(obj):
    """Round floats to 2 decimals so the LLM copies clean numbers."""
    if isinstance(obj, float):
        return round(obj, 2)
    if isinstance(obj, dict):
        return {k: _compact(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_compact(v) for v in obj]
    return obj


def explain(question: str, result: ToolResult, client: LLMClient) -> str:
    user = EXPLAINER_USER.format(
        question=question, intent=result.intent,
        facts=json.dumps(_compact(result.facts), ensure_ascii=False, default=str),
        rows=json.dumps(_compact(result.rows[:10]), ensure_ascii=False, default=str),
        filters=json.dumps(result.filters, ensure_ascii=False, default=str),
        notes=json.dumps(result.notes, ensure_ascii=False))
    return client.complete([{"role": "system", "content": EXPLAINER_SYSTEM},
                            {"role": "user", "content": user}], max_tokens=EXPLAINER_MAX_TOKENS)
