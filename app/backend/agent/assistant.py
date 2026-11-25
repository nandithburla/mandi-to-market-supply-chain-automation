"""
AI assistant orchestrator.

  question
    -> entity extraction (always, no AI)                       agent/entities.py
    -> intent: LLM plan if available, else keyword router        agent/planner.py / fallback_router.py
    -> ONE fixed database tool (read-only SQL / analytics)       agent/tools/
    -> answer: LLM explanation that passes the number check,     agent/planner.py + agent/grounding.py
               otherwise the database template answer             agent/templates.py

The database answer is computed first and is always available, so an AI failure can never
produce an empty or invented reply.
"""

from __future__ import annotations

import logging

from agent import grounding, planner, templates
from agent.catalog import get_catalog
from agent.entities import extract_entities
from agent.fallback_router import classify
from agent.llm_client import LLMError, get_client
from agent.tools.base import ToolResult
from agent.tools.registry import TOOLS

logger = logging.getLogger("agent")

NOTICE_UNAVAILABLE = "The AI service is unavailable right now, so this answer comes directly from the database."
NOTICE_REJECTED = ("The AI explanation contained figures that are not in the database results, so the "
                   "database answer is shown instead.")


def _run_tool(intent: str, ents) -> ToolResult:
    return TOOLS.get(intent, TOOLS["help"])(ents)


def answer(question: str) -> dict:
    q = (question or "").strip()
    catalog = get_catalog()
    ents = extract_entities(q, catalog)
    intent = classify(q, ents)
    client = get_client()
    source, notice = "database", None

    if client.configured:
        try:
            p = planner.plan(q, ents, catalog, client)
            intent, ents = planner.apply_plan(p, intent, ents, catalog)
        except LLMError as exc:
            logger.info("planner fell back to keyword routing: %s", exc.reason)
            if not exc.reason.startswith("invalid_plan"):
                notice = NOTICE_UNAVAILABLE

    result = _run_tool(intent, ents)
    text = templates.render(result)

    if client.configured and notice is None and not result.empty and result.intent != "help":
        try:
            llm_text = planner.explain(q, result, client)
            g = grounding.check(llm_text, result.facts, result.rows, result.filters, result.notes, q)
            if g.ok:
                text, source = llm_text, "llm"
            else:
                logger.warning("LLM answer rejected, unsupported numbers: %s", g.unsupported[:10])
                notice = NOTICE_REJECTED
        except LLMError as exc:
            logger.info("explainer unavailable: %s", exc.reason)
            notice = NOTICE_UNAVAILABLE

    return {
        "answer": text,
        "intent": result.intent,
        "data": result.rows or None,
        "chart": None,                  # kept for API compatibility; React draws charts from "data"
        "chart_hint": result.chart_hint,
        "source": source,               # "llm" or "database"
        "filters": result.filters,
        "notice": notice,
        "facts": result.facts,
    }
