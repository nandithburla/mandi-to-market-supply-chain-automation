"""
Conversational messages: greetings, "how are you", thanks, goodbye, "who are you", "what can you do".

These are answered HERE, before any database tool runs, so a "hello" never triggers analytics and
never dumps the whole dataset description. Replies vary (and notice an ongoing conversation through
the optional history), so the assistant does not repeat the same sentence every time.
"""

from __future__ import annotations

import re
import zlib

from agent.catalog import Catalog
from agent.entities import Entities, fmt_date

GREETING = re.compile(r"^\W*(hi+|hello+|hey+|hii+|helo|hlo|namaste|namaskar|namaskaram|vanakkam|sat sri akal|"
                      r"good (morning|afternoon|evening|day)|greetings|yo)\b")
HOW_ARE_YOU = re.compile(r"\bhow (are|r) (you|u|things)\b|\bhow'?s it going\b|\bhow do you do\b|\bwhat'?s up\b|\bkaise ho\b")
THANKS = re.compile(r"\b(thanks?|thank (you|u)|thx|tnx|ty|dhanyavaa?d|shukriya|much appreciated|appreciate it)\b")
BYE = re.compile(r"\b(bye|goodbye|see (you|ya)|good night|take care|that'?s all)\b")
IDENTITY = re.compile(r"\b(who are you|what are you|your name|introduce yourself|who (made|built) you)\b")
CAPABILITIES = re.compile(r"\b(what (can|do) you (do|know|answer)|what are you able|how can you help|how do i use|"
                          r"what (questions|things|kind of questions) can i ask|your (capabilities|features)|"
                          r"what can i ask|how does this work)\b")
WEAK_HELP = re.compile(r"^\W*(help|help me|can you help( me)?|i need help)\W*$")
ACK = re.compile(r"^\W*(ok|okay|k|cool|great|nice|fine|got it|alright|sure|perfect|awesome|good)\W*$")

# Words that mean the message is really a DATA question (then it is not small talk even if it
# also says "hello" or "thanks").
DATA_WORDS = re.compile(r"\b(mandi|mandis|market|arrival|arrivals|price|prices|msp|turnover|value|crop|crops|rain\w*|"
                        r"weather|temperature|humidity|transport|transit|warehouse|delay|risk|season|kharif|rabi|"
                        r"zaid|trend|forecast|sell|compare|highest|lowest|top|date|data|record)\b")


def detect(question: str, ents: Entities) -> str | None:
    """Return the kind of conversational message, or None if the question is about the data."""
    q = re.sub(r"\s+", " ", (question or "").lower()).strip()
    if not q:
        return "greeting"
    if CAPABILITIES.search(q) or WEAK_HELP.search(q):
        return "capabilities"
    has_data = bool(DATA_WORDS.search(q) or ents.crops or ents.mandis or ents.states or ents.warehouse)
    if has_data:
        return None
    if IDENTITY.search(q):
        return "identity"
    if THANKS.search(q):
        return "thanks"
    if BYE.search(q):
        return "goodbye"
    if HOW_ARE_YOU.search(q):
        return "how_are_you"
    if GREETING.search(q):
        return "greeting"
    if ACK.search(q):
        return "acknowledgement"
    return None


def _pick(options: list[str], seed: str) -> str:
    """Deterministic variety: the same message gets the same reply, different messages differ."""
    return options[zlib.crc32(seed.encode()) % len(options)]


def reply(kind: str, question: str, catalog: Catalog, history: list[str] | None = None) -> dict:
    """Build the conversational answer (no database tool is used except the catalog of names)."""
    returning = bool(history)
    q = (question or "").strip()
    ql = q.lower()
    if kind == "greeting":
        if returning:
            text = "Hello again! What else would you like to check in the mandi data?"
        elif re.match(r"^\W*(hi+|hey+|hii+|yo)\b", ql):
            text = "Hi! What would you like to know about the mandi market today?"
        elif re.match(r"^\W*(namaste|namaskar\w*|vanakkam|sat sri akal)\b", ql):
            text = ("Namaste! What would you like to know today? Ask me about mandi arrivals, crop prices and "
                    "MSP, turnover, seasons, weather or transport.")
        else:
            text = ("Hello! How can I help you today? You can ask me about mandis, crop arrivals, prices, MSP, "
                    "weather, seasons or transportation.")
    elif kind == "how_are_you":
        text = ("I'm doing well, thank you for asking! What would you like to know about the mandi market today? "
                "For example, the mandi with the highest wheat arrivals or crops selling below MSP.")
    elif kind == "thanks":
        # first thanks: the standard reply; later ones vary so the assistant does not sound repetitive
        text = "You're welcome! Let me know if you need anything else." if not returning else _pick([
            "Happy to help! Ask me anytime if you want to check another crop or mandi.",
            "You're welcome! Anything else you'd like to look at?",
            "Glad that helped! Is there another mandi or crop you want to check?"], q + str(len(history or [])))
    elif kind == "goodbye":
        text = "Goodbye! Come back any time you have a question about mandi prices, arrivals or MSP."
    elif kind == "acknowledgement":
        text = "Great! Anything else you'd like to check?"
    elif kind == "identity":
        text = ("I'm the Mandi-to-Market AI Agri Assistant. I answer questions using this project's mandi "
                "database: arrivals, prices and MSP, estimated turnover, weather and transport. Every figure I "
                "give comes from the database; I don't make up numbers. What would you like to know?")
    else:  # capabilities
        text = capabilities_text(catalog)
    return {"answer": text, "intent": "conversation", "facts": {"kind": kind}}


def capabilities_text(catalog: Catalog) -> str:
    """What the assistant can actually do, with the real coverage read from the database."""
    return (
        f"I answer questions from the project's mandi database, which covers {fmt_date(catalog.date_min)} to "
        f"{fmt_date(catalog.date_max)}: {len(catalog.mandis)} mandis in {', '.join(catalog.states)} and the crops "
        f"{', '.join(catalog.crops)}. I can help with:\n"
        "• Arrivals: highest or lowest mandis, by state or district, comparisons, monthly trends and 14-day forecasts\n"
        "• Turnover: estimated market value by mandi (arrival quantity × recorded modal price)\n"
        "• Prices and MSP: prices above or below MSP, cheapest mandis, price trends and forecasts, sell-or-wait data\n"
        "• Seasons: Rabi, Kharif and Zaid crops (general knowledge) with the real arrival patterns from the data\n"
        "• Weather: rainfall, temperature, humidity, and how rainfall relates to arrivals\n"
        "• Transport: warehouses, transit times and delays\n"
        "• Mandi risk scores and a profile of any mandi\n"
        "Try: “Which mandi has the highest wheat arrivals?” or “Which mandis sell mustard below MSP?”"
    )
