"""
AI assistant orchestrator.

  question (+ optional recent questions from the chat, for follow-ups)
    -> 1. conversational message? (hello, thanks, what can you do)  agent/conversation.py   no database tool
    -> 2. entity + date extraction (always, no AI)                   agent/entities.py
    -> 3. follow-up? ("what about rice?", "yes") -> reuse the previous question's topic
    -> 4. intent: LLM plan if available, else keyword router         agent/planner.py / fallback_router.py
    -> 5. date coverage check: a period outside the database is never silently replaced; the answer
          explains the real coverage (read from the database) and offers the available period
    -> 6. ambiguous? ask a clarification question; not about the data? explain the limitation
    -> 7. ONE fixed database tool (parameterised, read-only SQL)     agent/tools/
    -> 8. answer: LLM explanation that passes the number check,      agent/planner.py + agent/grounding.py
              otherwise the database template answer              agent/templates.py

The database answer is computed first and is always available, so an AI failure can never
produce an empty or invented reply.
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta

from agent import conversation, grounding, planner, templates
from agent.catalog import get_catalog
from agent.entities import Entities, extract_entities, fmt_date
from agent.fallback_router import classify
from agent.llm_client import LLMError, get_client
from agent.tools.base import ToolResult
from agent.tools.registry import TOOLS

logger = logging.getLogger("agent")

NOTICE_UNAVAILABLE = "The AI service is unavailable right now, so this answer comes directly from the database."
NOTICE_REJECTED = ("The AI explanation contained figures that are not in the database results, so the "
                   "database answer is shown instead.")

# Intents decided reliably by keywords; the LLM planner may refine filters but not replace these.
STRONG_INTENTS = {"data_coverage", "crop_list", "season", "turnover", "clarify"}
# Intents that answer from the data and can use "latest" = last 30 days in the database.
LATEST_WINDOW_INTENTS = {"prices", "arrivals", "turnover", "weather"}
DATA_INTENTS = set(TOOLS) - {"help"}

AFFIRM = re.compile(r"^\W*(yes|yeah|yep|yup|sure|ok(ay)?( please)?|please( do)?|go ahead|do it|haan|ha)\W*$")
FOLLOW_UP = re.compile(r"^\W*(and|what about|how about|same for|also|only|now|then|ok and|but|for)\b|"
                       r"^\W*(in|at)\s+\w+\W*$")


def _clean_history(history) -> list[str]:
    """At most the last 6 previous user questions, as plain strings of at most 500 characters."""
    out = []
    for h in (history or [])[-6:]:
        if isinstance(h, str) and h.strip():
            out.append(h.strip()[:500])
    return out


def _run_tool(intent: str, ents) -> ToolResult:
    return TOOLS.get(intent, TOOLS["help"])(ents)


def _response(text: str, intent: str, ents: Entities, *, source: str | None = "database", facts=None,
              notice=None) -> dict:
    return {"answer": text, "intent": intent, "data": None, "chart": None, "chart_hint": None,
            "source": source, "filters": ents.to_filters() if ents else {}, "notice": notice,
            "facts": facts or {}}


def _merge_follow_up(prev: Entities, cur: Entities) -> Entities:
    """Previous question's filters, overridden by anything the follow-up names."""
    for f in ("crops", "mandis", "states", "seasons"):
        if getattr(cur, f):
            setattr(prev, f, getattr(cur, f))
    for f in ("district", "warehouse", "top_n", "order"):
        if getattr(cur, f):
            setattr(prev, f, getattr(cur, f))
    if cur.requested_label or cur.date_from:
        for f in ("date_from", "date_to", "period_label", "requested_from", "requested_to",
                  "requested_label", "coverage", "year_assumed"):
            setattr(prev, f, getattr(cur, f))
    prev.unknown_mandi, prev.mandi_suggestions = cur.unknown_mandi, cur.mandi_suggestions
    prev.wants_latest = cur.wants_latest or prev.wants_latest
    return prev


def _topic(intent: str, ents: Entities) -> str:
    """Words for 'I cannot calculate <topic> for 2025'."""
    word = "lowest" if ents.order == "asc" else "highest"
    crop = (", ".join(ents.crops) + " ") if ents.crops else ""
    return {
        "turnover": f"the {word}-turnover mandi",
        "arrivals": f"the mandi with the {word} {crop.lower()}arrivals",
        "arrivals_comparison": f"the {crop.lower()}arrivals comparison",
        "arrivals_trend": f"the {crop.lower()}arrivals trend",
        "prices": f"{crop}prices versus MSP".strip(),
        "price_trend": f"the {crop.lower()}price trend",
        "sell_advice": "the sell-or-wait figures",
        "risk": "the mandi risk scores",
        "weather": "the weather figures",
        "weather_impact": "the rainfall–arrivals relationship",
        "transport": "the transit times",
        "mandi_profile": "this mandi profile",
    }.get(intent, "an answer to this question")


def _out_of_range(intent: str, ents: Entities, catalog) -> dict:
    lo, hi, req = fmt_date(catalog.date_min), fmt_date(catalog.date_max), ents.requested_label
    topic = _topic(intent, ents)
    text = (f"Your current database contains records from {lo} to {hi}. It does not contain {req} records, so I "
            f"cannot calculate {topic} for {req} from this dataset.\n\nWould you like me to calculate {topic} for the "
            f"available period ({lo} – {hi}) instead? Just reply “yes”.")
    return _response(text, "out_of_range", ents, facts={
        "requested_period": req, "available_from": catalog.date_min.isoformat(),
        "available_to": catalog.date_max.isoformat(), "would_have_used_tool": intent})


def _clarify(ents: Entities) -> dict:
    """'Compare wheat arrivals between two mandis' without naming them: suggest two real mandis."""
    crop = ents.crops[0] if ents.crops else None
    top = TOOLS["arrivals"](Entities(crops=ents.crops, states=ents.states, date_from=ents.date_from,
                                     date_to=ents.date_to, period_label=ents.period_label, top_n=2)).rows
    names = [r["mandi"] for r in top]
    what = f"{crop.lower()} arrivals" if crop else "arrivals"
    text = f"Which two mandis would you like to compare for {what}?"
    if len(names) == 2:
        text += (f" For example, the two mandis with the most {what} are {names[0]} and {names[1]}. You can ask: "
                 f"“Compare {what} in {names[0]} and {names[1]}”.")
    return _response(text, "clarify", ents, facts={"suggested_mandis": names})


def _unsupported(ents: Entities, catalog) -> dict:
    if ents.unknown_mandi:
        res = ToolResult("unsupported", filters=ents.to_filters(), empty=True,
                         facts={"unknown_mandi": ents.unknown_mandi, "suggestions": ents.mandi_suggestions})
        return _response(templates.render(res), "unsupported", ents)
    text = (f"Sorry, I can't answer that one. I only have this project's mandi data ({fmt_date(catalog.date_min)} to "
            f"{fmt_date(catalog.date_max)}): crop arrivals, prices and MSP, estimated turnover, crop seasons, weather, "
            "transport and mandi risk. Try, for example, “Which mandis sell mustard below MSP?” or “Which mandi has the "
            "highest turnover?”")
    return _response(text, "unsupported", ents)


def _period_notes(ents: Entities, intent: str, catalog) -> list[str]:
    notes = []
    if ents.coverage == "partial":
        notes.append(f"You asked about {ents.requested_label}, but the database only covers "
                     f"{fmt_date(catalog.date_min)} to {fmt_date(catalog.date_max)}, so this answer uses "
                     f"{fmt_date(ents.date_from)} – {fmt_date(ents.date_to)}.")
    if ents.year_assumed and ents.period_label:
        notes.append(f"No year was given, so {ents.period_label} (the year in the database) was used.")
    if ents.wants_latest and intent not in ("data_coverage",):
        notes.append(f"“Latest” or “current” here means the most recent data in the database (up to "
                     f"{fmt_date(catalog.date_max)}), not today's live market.")
    return notes


def answer(question: str, history: list[str] | None = None) -> dict:
    q = (question or "").strip()
    history = _clean_history(history)
    catalog = get_catalog()
    ents = extract_entities(q, catalog)

    # 3a. "yes" after an out-of-range answer -> same question for the available period
    reuse_previous = False
    if history and AFFIRM.search(q.lower()):
        prev_q = history[-1]
        prev_ents = extract_entities(prev_q, catalog)
        if prev_ents.coverage == "none":
            ents, q, reuse_previous = prev_ents, prev_q, True
            for f in ("date_from", "date_to", "period_label", "requested_from", "requested_to",
                      "requested_label", "coverage"):
                setattr(ents, f, None)

    # 1. conversation: greetings, thanks, capabilities ... never sent to the analytics tools
    if not reuse_previous:
        kind = conversation.detect(q, ents)
        if kind:
            r = conversation.reply(kind, q, catalog, history)
            return _response(r["answer"], "conversation", ents, source=None, facts=r["facts"])

    # 3b. short follow-ups ("what about rice?", "and in Punjab?") keep the previous topic
    intent = classify(q, ents)
    if history and not reuse_previous:
        names_something = bool(ents.crops or ents.mandis or ents.states or ents.district or ents.requested_label)
        if FOLLOW_UP.search(q.lower()) or (intent in ("unsupported", "help") and names_something):
            for prev_q in reversed(history):
                prev_ents = extract_entities(prev_q, catalog)
                prev_intent = classify(prev_q, prev_ents)
                if prev_intent in DATA_INTENTS and prev_intent != "clarify":
                    ents, intent = _merge_follow_up(prev_ents, ents), prev_intent
                    break

    client = get_client()
    source, notice = "database", None

    # 4. LLM planner (optional) refines the intent/filters; keyword-certain intents are kept.
    #    Skipped when the keywords already found the topic AND what it is about (crop, mandi, place,
    #    warehouse, season): then the LLM is only used to explain -> 1 API call instead of 2 (the free
    #    OpenRouter tier allows 50 requests per day).
    router_confident = intent in STRONG_INTENTS or (
        intent in DATA_INTENTS and bool(ents.crops or ents.mandis or ents.states or ents.district
                                        or ents.warehouse or ents.seasons))
    if client.configured and ents.coverage != "none" and intent != "clarify" and not router_confident:
        try:
            p = planner.plan(q, ents, catalog, client)
            intent, ents = planner.apply_plan(p, intent, ents, catalog, keep_router=intent in STRONG_INTENTS)
        except LLMError as exc:
            logger.info("planner fell back to keyword routing: %s", exc.reason)
            if not exc.reason.startswith("invalid_plan"):
                notice = NOTICE_UNAVAILABLE

    # 5. requested period entirely outside the database: explain, never substitute another year
    if ents.coverage == "none" and intent not in ("data_coverage", "crop_list"):
        return _out_of_range(intent, ents, catalog)

    # 6. ambiguous or unrelated questions
    if intent == "clarify":
        return _clarify(ents)
    if intent == "unsupported":
        return _unsupported(ents, catalog)

    # "current price" / "latest arrivals" -> the latest 30 days that exist in the database
    if ents.wants_latest and not ents.date_from and intent in LATEST_WINDOW_INTENTS:
        ents.date_to = catalog.date_max
        ents.date_from = max(catalog.date_min, catalog.date_max - timedelta(days=29))
        ents.period_label = f"latest 30 days in the database ({fmt_date(ents.date_from)} – {fmt_date(ents.date_to)})"

    # 7. one database tool
    result = _run_tool(intent, ents)
    result.notes = _period_notes(ents, intent, catalog) + result.notes
    text = templates.render(result)

    # 8. LLM explanation, accepted only if every number is found in the database results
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
