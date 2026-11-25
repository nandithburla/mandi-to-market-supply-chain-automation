"""
Keyword-based intent router. Used when no AI service is configured, when the AI service
fails, or when the AI returns an invalid plan. It always produces a usable intent.
"""

from __future__ import annotations

import re

from agent.entities import Entities

INTENTS = (
    "arrivals", "arrivals_trend", "arrivals_comparison",
    "prices", "price_trend", "sell_advice",
    "risk", "weather", "weather_impact", "transport", "mandi_profile", "help",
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


def classify(question: str, ents: Entities) -> str:
    q = question.lower()
    has_price, has_arr = _any(q, PRICE), _any(q, ARRIVAL)
    has_trend = _any(q, TREND) or ents.forecast

    if _any(q, RISK):
        return "risk"
    if _any(q, WEATHER) and (_any(q, IMPACT) or has_arr):
        return "weather_impact"
    if _any(q, SELL) and (ents.crops or has_price):
        return "sell_advice"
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
    if _any(q, HELP):
        return "help"
    if ents.crops:
        return "prices"
    return "help"
