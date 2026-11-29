"""
Deterministic entity extraction: pulls crops, mandis, places, time periods and ranking
instructions out of a question. Works without any AI service.
"""

from __future__ import annotations

import calendar
import difflib
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from agent.catalog import Catalog, Mandi

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_RE = re.compile(r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b")
_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                 "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20}
_ASC = ("lowest", "least", "minimum", "cheapest", "smallest", "fewest", "bottom", "lower", "shortest", "fastest")
_DESC = ("highest", "most", "maximum", "top", "largest", "biggest", "best", "peak", "higher", "longest",
         "slowest", "worst", "riskiest")
_STATE_ALIASES = {"up": "Uttar Pradesh", "u.p.": "Uttar Pradesh", "u.p": "Uttar Pradesh"}
_STOPWORDS = {"the", "which", "a", "an", "each", "every", "all", "any", "top", "that", "this", "whose",
              "per", "by", "what", "my", "our", "your", "in", "at", "of", "for", "from", "to", "best",
              "worst", "local", "nearest", "nearby", "which", "highest", "lowest", "these", "those"}


@dataclass
class Entities:
    crops: list[str] = field(default_factory=list)
    mandis: list[Mandi] = field(default_factory=list)
    unknown_mandi: str | None = None
    mandi_suggestions: list[str] = field(default_factory=list)
    states: list[str] = field(default_factory=list)
    district: str | None = None
    warehouse: str | None = None
    date_from: date | None = None      # period actually USED (always inside the database coverage)
    date_to: date | None = None
    period_label: str | None = None
    # What the user ASKED for, before comparing with the database coverage (never silently replaced).
    requested_from: date | None = None
    requested_to: date | None = None
    requested_label: str | None = None
    coverage: str | None = None        # None (no period asked) | "full" | "partial" | "none"
    year_assumed: bool = False         # months given without a year -> the database year was used
    wants_latest: bool = False         # "latest", "current", "today", "now" ...
    compare_unnamed_mandis: bool = False  # "compare ... between two mandis" without naming them
    seasons: list[str] = field(default_factory=list)  # "Rabi", "Kharif", "Zaid" named in the question
    top_n: int | None = None
    order: str | None = None          # "desc" | "asc"
    below_msp: bool = False
    above_msp: bool = False
    msp_focus: bool = False
    price_level_focus: bool = False   # asking about price level (cheapest/highest price) rather than MSP gap
    forecast: bool = False

    @property
    def crop(self) -> str | None:
        return self.crops[0] if len(self.crops) == 1 else None

    def to_filters(self) -> dict:
        """JSON-safe summary of what the answer was filtered on (shown to the user)."""
        out: dict = {}
        if self.crops:
            out["crops"] = self.crops
        if self.mandis:
            out["mandis"] = [m.name for m in self.mandis]
        if self.states:
            out["states"] = self.states
        if self.district:
            out["district"] = self.district
        if self.warehouse:
            out["warehouse"] = self.warehouse
        if self.date_from or self.date_to:
            out["period"] = {"from": self.date_from.isoformat() if self.date_from else None,
                             "to": self.date_to.isoformat() if self.date_to else None,
                             "label": self.period_label}
        if self.requested_label and self.coverage in ("partial", "none"):
            out["requested_period"] = {"from": self.requested_from.isoformat() if self.requested_from else None,
                                       "to": self.requested_to.isoformat() if self.requested_to else None,
                                       "label": self.requested_label, "coverage": self.coverage}
        if self.top_n:
            out["top_n"] = self.top_n
        if self.order:
            out["order"] = "highest first" if self.order == "desc" else "lowest first"
        if self.below_msp:
            out["below_msp_only"] = True
        if self.above_msp:
            out["above_msp_only"] = True
        if self.forecast:
            out["forecast"] = True
        return out


def _has_word(text: str, phrase: str) -> bool:
    if not phrase.isascii():
        return phrase in text
    return re.search(r"(?<![\w-])" + re.escape(phrase) + r"(?![\w-])", text) is not None


def _first_position(text: str, phrase: str) -> int:
    if not phrase.isascii():
        return text.find(phrase)
    m = re.search(r"(?<![\w-])" + re.escape(phrase) + r"(?![\w-])", text)
    return m.start() if m else -1


# Everyday words that look like crop names to a spelling matcher ("price" ~ "rice") and must never be
# "corrected" into a crop.
_FUZZY_STOP = {"price", "prices", "priced", "pricing", "rise", "rises", "rate", "rates", "wise", "nice", "mice",
               "while", "where", "when", "what", "which", "whats", "white", "wheel", "meet", "sweet", "most",
               "must", "mustn", "custard", "mandi", "mandis", "market", "markets", "rain", "rainy", "trade",
               "matter", "mate", "case", "cases", "base", "basic", "about", "after", "twice", "advice", "slice",
               "season", "seasons", "seasonal", "reason", "reasons", "person", "corner", "control", "common"}


def _extract_crops(q: str, catalog: Catalog) -> list[str]:
    found: list[tuple[int, str]] = []
    for alias, canonical in catalog.crop_aliases.items():
        pos = _first_position(q, alias)
        if pos >= 0:
            found.append((pos, canonical))
    # misspelled crop names, also next to correctly spelled ones ("maize vs cottn")
    exact = {c for _, c in found}
    found += [(pos, crop) for pos, crop in _fuzzy_crops(q, catalog) if crop not in exact]
    ordered: list[str] = []
    for _, crop in sorted(found):
        if crop not in ordered:
            ordered.append(crop)
    return ordered


def _fuzzy_crops(q: str, catalog: Catalog) -> list[tuple[int, str]]:
    """Spelling mistakes: 'wheet' -> Wheat, 'mustrd' -> Mustard, 'maiz' -> Maize.

    Only for words that are not already a known crop name, only for words of 4+ letters, never for the common
    words in _FUZZY_STOP, and only for close matches (similarity >= 0.8). Only the English crop names
    are spelling targets (local words such as 'sarson' are matched exactly only), because short local
    words look too much like everyday English ('season' ~ 'sarson')."""
    names = [c.lower() for c in catalog.crops if c.isascii() and len(c) >= 4]
    out = []
    for m in re.finditer(r"[a-z]{4,}", q):
        word = m.group(0)
        if word in _FUZZY_STOP or word in catalog.crop_aliases:
            continue
        hit = difflib.get_close_matches(word, names, n=1, cutoff=0.8)
        if hit:
            out.append((m.start(), catalog.canonical_crop(hit[0])))
    return out


def _extract_mandis(q: str, catalog: Catalog) -> tuple[list[Mandi], str | None, list[str]]:
    exact = [m for m in catalog.mandis if m.name.lower() in q]
    if exact:
        # drop shorter names contained in a longer matched name
        exact = [m for m in exact if not any(m is not o and m.name.lower() in o.name.lower() for o in exact)]
        return exact, None, []

    # "Jaipur", "kochi market" -> every mandi in that city
    by_city = [m for m in catalog.mandis if m.city and _has_word(q, m.city)]
    if by_city:
        return by_city, None, []

    # Something that looks like a mandi name but is not in the data
    for m in re.finditer(r"([a-z][a-z.\-]*(?:\s+[a-z][a-z.\-]*){0,2})\s+(?:grain\s+)?(?:mandi|market|apmc)\b", q):
        words = [w for w in m.group(1).split() if w not in _STOPWORDS and w not in catalog.crop_aliases]
        if not words:
            continue
        phrase = " ".join(words[-2:])
        names = [x.name for x in catalog.mandis]
        suggestions = difflib.get_close_matches(f"{phrase} mandi", [n.lower() for n in names], n=3, cutoff=0.6)
        suggestions = [n for n in names if n.lower() in suggestions]
        return [], phrase.title(), suggestions
    return [], None, []


def _extract_states(q: str, raw: str, catalog: Catalog) -> list[str]:
    out = [s for s in catalog.states if _has_word(q, s.lower())]
    if re.search(r"(?<![A-Za-z])U\.?P\.?(?![A-Za-z])", raw) and "Uttar Pradesh" in catalog.states:
        if "Uttar Pradesh" not in out:
            out.append("Uttar Pradesh")
    return out


def _extract_warehouse(q: str, catalog: Catalog) -> str | None:
    for wh in catalog.warehouses:
        low = wh.lower()
        aliases = {low, low.replace("-", " ")}
        if low.startswith("wh-"):
            region = low[3:]
            aliases |= {f"{region} warehouse", f"warehouse {region}", f"{region} wh"}
        if any(_has_word(q, a) for a in aliases):
            return wh
    return None


def _month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def fmt_date(d: date) -> str:
    """1 January 2026 (how dates are written in answers)."""
    return f"{d.day} {calendar.month_name[d.month]} {d.year}"


_YEAR_RE = re.compile(r"\b(19[89]\d|20\d{2})\b")


def _extract_year_period(q: str) -> tuple[date | None, date | None, str | None]:
    """Periods that name a YEAR explicitly: 'in 2025', 'March 2025', 'from Jan 2025 to Mar 2026',
    'between 2024 and 2026', 'since 2025'. Returned exactly as asked (not clipped to the data)."""
    years = [int(y) for y in _YEAR_RE.findall(q)]
    if not years:
        return None, None, None
    # month + year pairs, e.g. "march 2025", "mar, 2025"
    pairs = [(MONTHS[m.group(1)], int(m.group(2))) for m in re.finditer(
        r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b[\s,]*(19[89]\d|20\d{2})\b", q)]
    is_range = bool(re.search(r"\b(between|from|till|until|through)\b|\bto\b|–", q)) and \
        (len(pairs) >= 2 or len(set(years)) >= 2)
    if re.search(r"\bsince\b", q):
        if pairs:
            m, y = pairs[0]
            return date(y, m, 1), None, f"since {calendar.month_name[m]} {y}"
        return date(years[0], 1, 1), None, f"since {years[0]}"
    if pairs and is_range and len(pairs) >= 2:
        (m1, y1), (m2, y2) = pairs[0], pairs[1]
        return (date(y1, m1, 1), _month_range(y2, m2)[1],
                f"{calendar.month_name[m1]} {y1} – {calendar.month_name[m2]} {y2}")
    if pairs:
        m, y = pairs[0]
        s, e = _month_range(y, m)
        return s, e, f"{calendar.month_name[m]} {y}"
    if is_range:
        y1, y2 = sorted(set(years))[:2]
        return date(y1, 1, 1), date(y2, 12, 31), f"{y1}–{y2}"
    # months named without their own year but one year in the sentence: "june to august 2025"
    months = [MONTHS[mm.group(1)] for mm in _MONTH_RE.finditer(q) if mm.group(1) != "may"]
    y = years[0]
    if months:
        a, b = (min(months[:2]), max(months[:2])) if len(months) >= 2 else (months[0], months[0])
        return date(y, a, 1), _month_range(y, b)[1], (
            f"{calendar.month_name[a]} {y}" if a == b else f"{calendar.month_name[a]}–{calendar.month_name[b]} {y}")
    return date(y, 1, 1), date(y, 12, 31), str(y)


def apply_coverage(e: "Entities", catalog: Catalog, req_from: date | None, req_to: date | None,
                   label: str | None) -> None:
    """Compare the requested period with the database coverage and set the period actually used.

    'none'    : no overlap at all -> no tool runs; the answer explains the coverage instead.
    'partial' : only the overlapping part is used, and a note says so.
    'full'    : used exactly as asked.
    The requested period is kept, so it is never silently replaced by another year."""
    if req_from is None and req_to is None:
        return
    lo, hi = catalog.date_min, catalog.date_max
    req_from = req_from or lo
    req_to = req_to or hi
    e.requested_from, e.requested_to, e.requested_label = req_from, req_to, label
    if req_to < lo or req_from > hi:
        e.coverage = "none"
        e.date_from = e.date_to = None
        e.period_label = None
        return
    used_from, used_to = max(req_from, lo), min(req_to, hi)
    e.coverage = "full" if (used_from == req_from and used_to == req_to) else "partial"
    e.date_from, e.date_to = used_from, used_to
    e.period_label = label if e.coverage == "full" else f"{fmt_date(used_from)} – {fmt_date(used_to)}"


def _extract_period(q: str, catalog: Catalog) -> tuple[date | None, date | None, str | None]:
    dmax, year = catalog.date_max, catalog.date_max.year

    m = re.search(r"\b(?:last|past|previous|recent)\s+(\d+|" + "|".join(_NUMBER_WORDS) + r")\s+(day|week|month)s?\b", q)
    single = re.search(r"\b(?:last|past|previous)\s+(day|week|month)\b", q)
    if m or single:
        n = (int(m.group(1)) if m.group(1).isdigit() else _NUMBER_WORDS[m.group(1)]) if m else 1
        unit = m.group(2) if m else single.group(1)
        days = {"day": 1, "week": 7, "month": 30}[unit] * n
        start = max(catalog.date_min, dmax - timedelta(days=days - 1))
        return start, dmax, f"last {n} {unit}{'s' if n > 1 else ''} of data (to {dmax.isoformat()})"
    if re.search(r"\b(this|current|latest|recent)\s+month\b", q):
        start, _ = _month_range(dmax.year, dmax.month)
        return start, dmax, f"{calendar.month_name[dmax.month]} {dmax.year} (latest month in the data)"

    months: list[int] = []
    for mm in _MONTH_RE.finditer(q):
        word = mm.group(1)
        if word == "may":
            before = q[:mm.start()].split()[-1:] or [""]
            if before[0] not in {"in", "during", "of", "for", "since", "from", "till", "until", "to", "between", "and"}:
                continue
        months.append(MONTHS[word])
    if not months:
        return None, None, None
    if len(months) >= 2 and re.search(r"\b(between|from|to|till|until|through)\b", q):
        a, b = sorted(months[:2])
        start, _ = _month_range(year, a)
        _, end = _month_range(year, b)
        return start, min(end, dmax), f"{calendar.month_name[a]}–{calendar.month_name[b]} {year}"
    if re.search(r"\bsince\b", q):
        start, _ = _month_range(year, months[0])
        return start, dmax, f"since {calendar.month_name[months[0]]} {year}"
    start, end = _month_range(year, months[0])
    return start, min(end, dmax), f"{calendar.month_name[months[0]]} {year}"


def _extract_top_n(q: str) -> int | None:
    m = re.search(r"\b(?:top|best|worst|bottom|first)\s+(\d+|" + "|".join(_NUMBER_WORDS) + r")\b", q) or \
        re.search(r"\b(\d+|" + "|".join(_NUMBER_WORDS) + r")\s+(?:mandis|markets|warehouses|crops|states)\b", q)
    if not m:
        return None
    n = int(m.group(1)) if m.group(1).isdigit() else _NUMBER_WORDS[m.group(1)]
    return max(1, min(n, 25))


def _extract_order(q: str) -> str | None:
    hits = [(_first_position(q, w), "asc") for w in _ASC] + [(_first_position(q, w), "desc") for w in _DESC]
    hits = [h for h in hits if h[0] >= 0]
    return min(hits)[1] if hits else None


def extract_entities(question: str, catalog: Catalog) -> Entities:
    raw = question.strip()
    q = re.sub(r"\s+", " ", raw.lower())
    e = Entities()
    e.crops = _extract_crops(q, catalog)
    e.mandis, e.unknown_mandi, e.mandi_suggestions = _extract_mandis(q, catalog)
    e.states = _extract_states(q, raw, catalog)
    if not e.mandis:
        e.district = next((d for d in catalog.districts if _has_word(q, d.lower())), None)
    e.warehouse = _extract_warehouse(q, catalog)
    yf, yt, ylabel = _extract_year_period(q)
    if ylabel:
        # the user named a year: keep exactly what they asked and check it against the database
        apply_coverage(e, catalog, yf, yt, ylabel)
    else:
        e.date_from, e.date_to, e.period_label = _extract_period(q, catalog)
        if e.date_from and _MONTH_RE.search(q) and not re.search(r"\b(last|past|previous|recent|this|current|latest)\b", q):
            # "in June" without a year -> June of the year the database covers; the answer says so
            e.year_assumed = True
            e.requested_from, e.requested_to, e.requested_label = e.date_from, e.date_to, e.period_label
            e.coverage = "full"
    e.seasons = [s for s, pat in (("Rabi", r"\brabi\b"), ("Kharif", r"\bkharif\b"), ("Zaid", r"\bza[iy]e?d\b"))
                 if re.search(pat, q)]
    e.wants_latest = bool(re.search(r"\b(latest|current|currently|today|todays|today's|now|right now|live|present)\b", q))
    e.compare_unnamed_mandis = bool(
        re.search(r"\b(compare|comparison|versus|vs\.?|difference)\b", q)
        and re.search(r"\b(two|2|both|these|those|different)\s+mandis?\b|\bbetween\s+(the\s+)?mandis\b|\bmandis\b", q))
    e.top_n = _extract_top_n(q)
    e.order = _extract_order(q)
    e.msp_focus = bool(re.search(r"\bmsp\b|minimum support|support price", q))
    e.below_msp = bool(re.search(r"\b(below|under|less than|lower than|beneath)\s+(the\s+)?(msp|minimum support|support price)", q))
    e.above_msp = bool(re.search(r"\b(above|over|more than|higher than)\s+(the\s+)?(msp|minimum support|support price)", q))
    e.price_level_focus = bool(re.search(r"\b(cheapest|costliest|expensive|price|prices|rate|rates)\b", q)) and not e.msp_focus
    e.forecast = bool(re.search(
        r"\b(forecast|predict|prediction|projection|outlook|next\s+(\d+\s+)?(day|days|week|weeks|month|fortnight)|"
        r"coming\s+(days|weeks)|in\s+future|future|will\s+(the\s+)?(price|prices|arrivals?)|expected)\b", q))
    return e
