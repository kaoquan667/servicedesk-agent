"""工具层：每个专家 Agent 只能调用自己名下的工具。

为什么要白名单（面试常问）：
- 缩小每个 Agent 的能力面：知识问答 Agent 不可能误建工单；
- 每次调用统一记录轨迹（谁、调了什么、参数、耗时、成功与否），可复盘；
- 工具内部异常不让整个会话崩：返回 {"error": ...} 由 Agent 决定怎么回复用户。
"""
from __future__ import annotations

import time
from typing import Any, Callable

from servicedesk import db, trace
from servicedesk.rag import index as rag

TOOLS: dict[str, Callable[..., Any]] = {
    "find_employee": db.find_employee,
    "list_devices": db.list_devices,
    "create_ticket": db.create_ticket,
    "get_ticket": db.get_ticket,
    "list_open_tickets": db.list_open_tickets,
    "check_access": db.check_access,
    "create_access_request": db.create_access_request,
    "grant_access": db.grant_access,
    "create_handoff": db.create_handoff,
    "search_kb": rag.search_kb,
}

AGENT_TOOLS: dict[str, list[str]] = {
    "ticket_agent": ["find_employee", "list_devices", "create_ticket"],
    "status_agent": ["find_employee", "get_ticket", "list_open_tickets"],
    "access_agent": ["find_employee", "check_access", "create_access_request", "grant_access"],
    "knowledge_agent": ["search_kb"],
    "chat_agent": ["find_employee"],
    "handoff_agent": ["create_handoff"],
}


def _brief(value: Any, limit: int = 60) -> Any:
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + "…"
    if isinstance(value, list):
        return f"[{len(value)} 项]"
    if isinstance(value, dict):
        return {k: _brief(v, limit) for k, v in list(value.items())[:6]}
    return value


def run_tool(agent: str, name: str, **kwargs: Any) -> Any:
    allowed = AGENT_TOOLS.get(agent, [])
    if name not in allowed:
        raise PermissionError(f"{agent} 无权调用工具 {name}")
    started = time.perf_counter()
    ok = True
    try:
        result = TOOLS[name](**kwargs)
    except Exception as exc:  # 工具失败返回错误对象，不中断整场会话
        ok = False
        result = {"error": f"{type(exc).__name__}: {exc}"}
    trace.record(
        "tool", name,
        agent=agent,
        args=_brief(kwargs),
        ok=ok,
        result=_brief(result),
        ms=round((time.perf_counter() - started) * 1000, 1),
    )
    return result
