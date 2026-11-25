"""
Number grounding check: every figure in an LLM-written answer must come from the database results.

If the LLM writes a number that is not in (or a simple rounding of) the tool output, the answer is
rejected and the deterministic database answer is shown instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

# 1,23,456.78 (Indian grouping), 123,456.78, 1234.5, -44.57 ; not parts of words like "WH-2"
_NUM = re.compile(r"(?<![\w.])-?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?(?![\w])")


def extract_numbers(text: str) -> list[float]:
    out = []
    for m in _NUM.finditer(text or ""):
        try:
            out.append(float(m.group(0).replace(",", "")))
        except ValueError:
            continue
    return out


def _collect(obj: Any, acc: set[float]) -> None:
    if obj is None or isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        acc.add(float(obj))
        acc.add(abs(float(obj)))
    elif isinstance(obj, str):
        for n in extract_numbers(obj):
            acc.add(n)
            acc.add(abs(n))
        # dates like 2026-06-30 -> 2026, 6, 30
        for part in re.findall(r"\d+", obj):
            acc.add(float(int(part)))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _collect(k, acc)
            _collect(v, acc)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            _collect(v, acc)


def allowed_numbers(*sources: Any) -> set[float]:
    acc: set[float] = set()
    for s in sources:
        _collect(s, acc)
    return acc


def _supported(value: float, allowed: Iterable[float]) -> bool:
    v = abs(value)
    if v.is_integer() and v <= 12:          # list positions, "top 5", month numbers
        return True
    if v.is_integer() and 1990 <= v <= 2100:  # years
        return True
    for a in allowed:
        if v == a:
            return True
        for nd in (0, 1, 2):
            if abs(v - round(a, nd)) < 1e-9:
                return True
        if a and abs(v - a) / abs(a) <= 0.005:  # within 0.5% (e.g. "about 2,540" for 2,537.08)
            return True
    return False


@dataclass
class GroundingResult:
    ok: bool
    unsupported: list[float] = field(default_factory=list)
    checked: int = 0


def check(answer: str, *sources: Any) -> GroundingResult:
    allowed = allowed_numbers(*sources)
    nums = extract_numbers(answer)
    bad = [n for n in nums if not _supported(n, allowed)]
    return GroundingResult(ok=not bad, unsupported=bad, checked=len(nums))
