"""专家节点共用的小工具。"""
from __future__ import annotations

import time

from langchain_core.messages import HumanMessage


def last_user_text(state: dict) -> str:
    for msg in reversed(state.get("messages") or []):
        if isinstance(msg, HumanMessage):
            return str(msg.content).strip()
    return ""


class Stopwatch:
    def __init__(self) -> None:
        self.start = time.perf_counter()

    def ms(self) -> float:
        return round((time.perf_counter() - self.start) * 1000, 1)
