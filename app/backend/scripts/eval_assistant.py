"""
Assistant evaluation: a fixed set of realistic questions with the expected tool and filters.

  python scripts/eval_assistant.py            # database mode (OPENROUTER_API_KEY not set)
  python scripts/eval_assistant.py --llm      # requires OPENROUTER_API_KEY in the environment

For each question it checks: correct tool (intent), correct filters (crop / mandi / state / period),
a non-empty answer, and in --llm mode whether the AI answer passed the number check (source=llm).
Exit code 1 if any intent/filter check fails.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.assistant import answer  # noqa: E402

CASES = [
    # (question, expected intent, expected filters subset)
    ("Which mandis have the highest wheat arrivals?", "arrivals", {"crops": ["Wheat"]}),
    ("kanak arrivals kitni hai?", "arrivals", {"crops": ["Wheat"]}),
    ("Top 3 mandis for cotton arrivals between June and August", "arrivals",
     {"crops": ["Cotton"], "top_n": 3, "period": {"from": "2026-06-01", "to": "2026-08-31"}}),
    ("Lowest maize arrivals in Uttar Pradesh", "arrivals", {"crops": ["Maize"], "states": ["Uttar Pradesh"]}),
    ("Compare wheat arrivals in Punjab and Haryana", "arrivals_comparison",
     {"crops": ["Wheat"], "states": ["Haryana", "Punjab"]}),
    ("How did sugarcane arrivals change month by month in UP?", "arrivals_trend",
     {"crops": ["Sugarcane"], "states": ["Uttar Pradesh"]}),
    ("Forecast rice arrivals for the next two weeks", "arrivals_trend", {"crops": ["Rice"], "forecast": True}),
    ("What is the price of wheat in Jaipur Mandi?", "prices", {"crops": ["Wheat"], "mandis": ["Jaipur Mandi"]}),
    ("Which mandis sell mustard below MSP?", "prices", {"crops": ["Mustard"], "below_msp_only": True}),
    ("What is the lowest price of cotton?", "prices", {"crops": ["Cotton"]}),
    ("गेहूं का भाव क्या है?", "prices", {"crops": ["Wheat"]}),
    ("makki ka rate Punjab mein", "prices", {"crops": ["Maize"], "states": ["Punjab"]}),
    ("Show me the price trend of maize in the last 3 months", "price_trend", {"crops": ["Maize"]}),
    ("Forecast mustard prices", "price_trend", {"crops": ["Mustard"], "forecast": True}),
    ("Which crops saw prices rise the most?", "price_trend", {}),
    ("Should I sell my wheat now or wait?", "sell_advice", {"crops": ["Wheat"]}),
    ("Which mandi has the highest risk?", "risk", {}),
    ("Which mandis in Punjab are riskiest?", "risk", {"states": ["Punjab"]}),
    ("How much rain fell in June?", "weather", {"period": {"from": "2026-06-01", "to": "2026-06-30"}}),
    ("Which was the hottest month?", "weather", {}),
    ("Does rainfall affect arrivals?", "weather_impact", {}),
    ("Which warehouse has the longest transport delay?", "transport", {}),
    ("Transit time to the north warehouse", "transport", {"warehouse": "WH-North"}),
    ("Tell me about Kochi APMC", "mandi_profile", {"mandis": ["Kochi APMC"]}),
    ("What is the price of rice in Delhi Mandi?", "prices", {"crops": ["Rice"]}),
    ("Hello", "conversation", {}),                      # small talk: no database tool (2026-11-29)
    ("Thank you", "conversation", {}),
    ("Which mandi has the highest turnover?", "turnover", {}),
    ("Which mandi had the highest turnover in 2025?", "out_of_range", {}),
    ("Which crops are available in the database?", "crop_list", {}),
    ("Which crops belong to the Rabi season?", "season", {}),
    ("What is the latest date available in your database?", "data_coverage", {}),
    ("Compare wheat arrivals between two mandis", "clarify", {"crops": ["Wheat"]}),
    ("Who won the cricket world cup?", "unsupported", {}),
]


def subset_ok(expected: dict, actual: dict) -> bool:
    for k, v in expected.items():
        a = actual.get(k)
        if isinstance(v, dict):
            if not isinstance(a, dict) or not subset_ok(v, a):
                return False
        elif isinstance(v, list):
            if sorted(v) != sorted(a or []):
                return False
        elif a != v:
            return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="use the OpenRouter key from the environment")
    args = ap.parse_args()
    if not args.llm:
        os.environ.pop("OPENROUTER_API_KEY", None)
    elif not os.getenv("OPENROUTER_API_KEY"):
        print("--llm needs OPENROUTER_API_KEY in the environment")
        return 2

    passed, llm_used, rows = 0, 0, []
    for q, intent, filters in CASES:
        t0 = time.perf_counter()
        r = answer(q)
        ms = (time.perf_counter() - t0) * 1000
        ok = r["intent"] == intent and subset_ok(filters, r["filters"]) and bool(r["answer"].strip())
        passed += ok
        llm_used += r["source"] == "llm"
        rows.append((ok, q, intent, r["intent"], r["source"], ms, r["notice"]))

    print(f"{'OK':4} {'expected':20} {'got':20} {'source':9} {'ms':>6}  question")
    for ok, q, exp, got, src, ms, notice in rows:
        print(f"{'PASS' if ok else 'FAIL':4} {exp:20} {got:20} {str(src):9} {ms:6.0f}  {q}"
              + (f"\n      notice: {notice}" if notice else ""))
    print(f"\nIntent + filter accuracy: {passed}/{len(CASES)}")
    if args.llm:
        print(f"Answers written by the LLM and accepted by the number check: {llm_used}/{len(CASES)}")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
