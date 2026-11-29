"""
Keyword-based intent router. Used when no AI service is configured, when the AI service
fails, or when the AI returns an invalid plan. It always produces a usable intent.
"""

from __future__ import annotations

import re

from agent.entities import Entities

INTENTS = (
    "arrivals", "arrivals_trend", "arrivals_comparison", "turnover",
    "prices", "price_trend", "sell_advice",
    "risk", "weather", "weather_impact", "transport", "mandi_profile",
    "season", "crop_list", "data_coverage", "clarify", "unsupported", "help",
)


def _any(q: str, pattern: str) -> bool:
    return re.search(pattern, q) is not None


PRICE = r"\b(price|prices|priced|rate|rates|msp|minimum support|support price|bhav|bhaav|daam|cost|cheap\w*|expensive|costliest|modal)\b"
ARRIVAL = r"\b(arrival|arrivals|arrive|arrived|arriving|supply|supplies|quantity|quantities|volume|volumes|inflow|quintals?|tonnes?|aamad|aavak)\b"
TRANSPORT = r"\b(transport\w*|transit|warehouse\w*|delay\w*|truck\w*|deliver\w*|logistic\w*|trips?|travel time|shipping)\b"
WEATHER = r"\b(weather|rain\w*|temperature\w*|humid\w*|hot\w*|cold\w*|heat|monsoon|climate|mausam|barish|wettest|driest)\b"
RISK = r"\b(risk\w*|danger\w*|vulnerab\w*|distress\w*|unsafe|alert\w*)\b"
TREND = (r"\b(trend\w*|over time|monthly|month by month|month[- ]wise|changed?|changing|increas\w*|decreas\w*|"
         r"ris(e|ing)|fall(ing)?|grow\w*|pattern\w*|histor\w*|movement|fluctuat\w*|went|going)\b")
IMPACT = r"\b(effect\w*|impact\w*|affect\w*|influenc\w*|relation\w*|correlat\w*|depend\w*|because of|due to)\b"
# advice questions only - "which mandis sell mustard" is a price question, not advice
SELL = (r"\b(should (i|we) (sell|hold|wait|store|keep)|sell (it |my \w+ )?(now|later|today)|"
        r"(sell|selling) or (wait|hold|store|keep)|hold (or|and) sell|wait (or|and) sell|"
        r"(right|best|good) time to sell|when (should (i|we) |to )sell|worth (selling|waiting))\b")
PROFILE = r"\b(about|profile|overview|details?|summary|tell me|information|info|describe)\b"
HELP = (r"^(hi|hello|hey|namaste|namaskar|good (morning|evening|afternoon)|thanks?|thank you)\b|"
        r"\b(what can you|how (do|can) (i|you)|help|what do you know|which questions)\b")
STATEWISE = r"\b(state[- ]wise|by state|each state|per state|across states|compare|comparison|versus|vs\.?)\b"
COMPARE = r"\b(compare|comparison|versus|vs\.?|difference between)\b"
# Questions about the database itself
COVERAGE = (r"\b(latest|last|earliest|first|oldest|newest|most recent)\s+(available\s+)?(date|day|record|data|entry)s?\b|"
            r"\bdate range\b|\b(time )?period (covered|of the data|available)\b|\bcoverage\b|"
            r"\bhow (old|recent|up to date|current) is (the|your|this) (data|database)\b|"
            r"\bwhat (dates|period|time period|years?)\b.*\b(data|database|records?|cover)\w*\b|"
            r"\b(data|database|records?)\b.*\b(start|end|from when|until when|up to)\b")
CROP_LIST = (r"\b(which|what|list|all|how many)\b.*\bcrops?\b.*\b(available|database|data|have|has|supported|"
             r"covered|tracked|traded|there)\b|\blist (of )?(all )?crops\b")
SEASON = r"\b(kharif|rabi|za[iy]e?d|seasons?|seasonal\w*|sowing|sown|sow|harvest\w*)\b"
TURNOVER = (r"\b(turnover|turn over|market value|trade value|traded value|value of (trade|arrivals|sales|goods)|"
            r"revenue|sales value|business|worth|money value|total value|monetary)\b")


def classify(question: str, ents: Entities) -> str:
    q = question.lower()
    has_price, has_arr = _any(q, PRICE), _any(q, ARRIVAL)
    has_trend = _any(q, TREND) or ents.forecast

    # questions about the database itself
    if _any(q, COVERAGE):
        return "data_coverage"
    if _any(q, CROP_LIST) and not (has_price or has_arr) and not ents.mandis and len(ents.crops) == 0:
        return "crop_list"
    if ents.mandis and _any(q, r"\bcrops?\b") and not (has_price or _any(q, TURNOVER)):
        return "mandi_profile"            # "which crops does Jaipur Mandi have" = mandi-wise crop availability
    if ents.seasons or (_any(q, SEASON) and not has_price):
        return "season"
    if _any(q, TURNOVER):
        return "turnover"
    # "compare wheat arrivals between two mandis" without naming them -> ask which ones
    if ents.compare_unnamed_mandis and len(ents.mandis) < 2 and not _any(q, r"\bstates?\b"):
        return "clarify"
    if len(ents.mandis) >= 2 and (has_arr or _any(q, COMPARE)) and not has_price:
        return "arrivals_comparison"
    if _any(q, r"\b(demand|supply|availability|available)\b") and (ents.crops or ents.mandis or ents.states) \
            and not has_price:
        return "arrivals"                 # supply into mandis = arrivals (the data has no demand figures)

    if _any(q, RISK):
        return "risk"
    if _any(q, WEATHER) and (_any(q, IMPACT) or has_arr):
        return "weather_impact"
    if _any(q, SELL):
        return "sell_advice"              # without a crop the tool asks "Which crop are you thinking of selling?"
    if _any(q, TRANSPORT):
        return "transport"
    if _any(q, WEATHER):
        return "weather"
    if has_price:
        return "price_trend" if has_trend else "prices"
    if has_arr:
        if has_trend:
            return "arrivals_trend"
        if len(ents.states) >= 2 or (_any(q, STATEWISE) and (len(ents.crops) >= 2 or _any(q, r"\bstates?\b"))):
            return "arrivals_comparison"
        return "arrivals"
    if ents.mandis and (_any(q, PROFILE) or not ents.crops):
        return "mandi_profile"
    if has_trend and ents.crops:
        return "price_trend"
    if ents.unknown_mandi:
        return "mandi_profile"
    if ents.warehouse:
        return "transport"
    if ents.crops or ents.states or ents.district:
        return "prices" if ents.crops else "arrivals"
    if _any(q, r"\b(mandis?|markets?|apmc)\b") and _any(q, r"\b(best|top|highest|lowest|largest|biggest|rank\w*|perform\w*)\b"):
        return "arrivals"                 # "which mandi performs best" -> ranking by arrivals
    if _any(q, HELP):
        return "help"
    return "unsupported"                  # not about this data: say so honestly
