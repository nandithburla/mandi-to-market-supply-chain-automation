"""Fixed list of tools the assistant (and the LLM planner) may use. Nothing outside this list runs."""

from __future__ import annotations

from typing import Callable

from agent.entities import Entities
from agent.tools.arrivals import arrivals_comparison, arrivals_ranking, arrivals_trend
from agent.tools.base import ToolResult
from agent.tools.dataset import crop_list, data_coverage
from agent.tools.market_value import turnover_ranking
from agent.tools.prices import price_trend, price_vs_msp, sell_advice
from agent.tools.profile import dataset_help, mandi_profile
from agent.tools.risk import risk_ranking
from agent.tools.season import season_info
from agent.tools.transport import transport_delays
from agent.tools.weather import weather_impact, weather_summary

TOOLS: dict[str, Callable[[Entities], ToolResult]] = {
    "arrivals": arrivals_ranking,
    "arrivals_comparison": arrivals_comparison,
    "arrivals_trend": arrivals_trend,
    "turnover": turnover_ranking,
    "prices": price_vs_msp,
    "price_trend": price_trend,
    "sell_advice": sell_advice,
    "risk": risk_ranking,
    "weather": weather_summary,
    "weather_impact": weather_impact,
    "transport": transport_delays,
    "mandi_profile": mandi_profile,
    "season": season_info,
    "crop_list": crop_list,
    "data_coverage": data_coverage,
    "help": dataset_help,
}

DESCRIPTIONS = {
    "arrivals": "rank mandis by crop arrival quantity (quintals) = supply; filters: crop, mandi, state, district, period, top_n, highest/lowest",
    "arrivals_comparison": "compare total arrivals between two or more named mandis, between states, or between crops",
    "arrivals_trend": "month-by-month arrivals for a crop/mandi/state, optional 14-day forecast",
    "turnover": "rank mandis by estimated turnover / market value in rupees (quantity x recorded price); also total market value",
    "prices": "modal price vs MSP by mandi and crop; below/above MSP; cheapest or highest prices; current prices",
    "price_trend": "month-by-month price of a crop (vs MSP), optional 14-day forecast",
    "sell_advice": "data summary for 'should I sell now or wait' for one crop: recent price, MSP gap, trend, forecast",
    "risk": "mandi risk scores 0-100 (MSP pressure, price volatility, arrival variability, weather)",
    "weather": "temperature, rainfall and humidity by month or for a period",
    "weather_impact": "relationship between rainfall/temperature and daily arrivals",
    "transport": "average transit hours and trips by destination warehouse (delays, logistics, routes)",
    "mandi_profile": "overview of one named mandi: location, crops available there, prices vs MSP, risk, transport",
    "season": "Rabi/Kharif/Zaid crops, sowing and harvest periods, seasonal arrival patterns of crops",
    "crop_list": "which crops exist in the database, with totals",
    "data_coverage": "what dates/period the database covers, the latest or earliest date available",
    "help": "questions about the assistant itself or anything not about this data",
}
