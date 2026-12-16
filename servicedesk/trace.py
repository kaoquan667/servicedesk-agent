"""请求级执行轨迹收集器。

为什么不把 trace 放进图状态里：
状态会被 LangGraph 的 checkpointer 按会话持久化，trace 越积越长；
而且每个节点都往同一个字段写会互相覆盖。
用一个 contextvars 收集器，每一轮请求开始时清空、结束时读取，
既不影响图状态，也能在并发请求之间互不串线。
"""
from __future__ import annotations

import contextvars
import time
from typing import Any

_events: contextvars.ContextVar[list[dict] | None] = contextvars.ContextVar(
    "sd_trace_events", default=None
)
_started: contextvars.ContextVar[float] = contextvars.ContextVar(
    "sd_trace_started", default=0.0
)


def begin() -> None:
    _events.set([])
    _started.set(time.perf_counter())


def record(kind: str, name: str = "", **data: Any) -> None:
    events = _events.get()
    if events is None:
        return
    event = {
        "kind": kind,                      # node / tool / route / guard
        "name": name,
        "at_ms": round((time.perf_counter() - _started.get()) * 1000, 1),
    }
    if data:
        event.update(data)
    events.append(event)


def snapshot() -> list[dict]:
    return list(_events.get() or [])


def elapsed_ms() -> float:
    if not _started.get():
        return 0.0
    return round((time.perf_counter() - _started.get()) * 1000, 1)
