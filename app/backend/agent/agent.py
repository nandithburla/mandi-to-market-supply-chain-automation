"""Compatibility entry point used by the FastAPI service layer (src/api/service.py)."""

from agent.assistant import answer


def ask_agent(query: str, history: list | None = None) -> dict:
    return answer(query, history)
