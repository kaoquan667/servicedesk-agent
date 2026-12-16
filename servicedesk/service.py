"""会话服务层：包一层图调用，给 CLI / FastAPI / 评测脚本共用。"""
from __future__ import annotations

import uuid
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from servicedesk import db, trace
from servicedesk.graph import build_graph

_GRAPH = None


def get_graph():
    """进程内单例：checkpointer 挂在图上，保证同一会话多轮共享状态。"""
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph(checkpointer=InMemorySaver())
    return _GRAPH


def reset_runtime() -> None:
    """清空图与内存中的会话状态（测试用）。"""
    global _GRAPH
    _GRAPH = None


def new_session_id() -> str:
    return "s-" + uuid.uuid4().hex[:8]


def chat(session_id: str, user_id: str, message: str) -> dict[str, Any]:
    db.ensure_db()
    trace.begin()
    graph = get_graph()
    config = {"configurable": {"thread_id": session_id}}
    state_in = {
        "messages": [HumanMessage(content=message)],
        "session_id": session_id,
        "user_id": user_id or "",
    }
    final = graph.invoke(state_in, config)
    events = trace.snapshot()
    latency = trace.elapsed_ms()
    final_handoff = bool(final.get("handoff_id"))
    events.append({"kind": "final", "intent": final.get("intent"),
                   "handoff": final_handoff, "ms": latency})
    return {
        "session_id": session_id,
        "user_id": user_id or "",
        "intent": final.get("intent") or "",
        "answer": final.get("answer") or "",
        "citations": final.get("citations") or [],
        "slots": final.get("slots") or {},
        "handoff": final_handoff,
        "handoff_id": final.get("handoff_id") or None,
        "route_source": final.get("route_source") or "rule",
        "attempts": int(final.get("attempts", 0) or 0),
        "summary": final.get("summary") or "",
        "profile": final.get("profile") or {},
        "messages": [
            {"role": "user" if isinstance(m, HumanMessage) else "assistant",
             "content": str(m.content)}
            for m in (final.get("messages") or [])
        ],
        "trace": events,
        "latency_ms": latency,
    }


def get_session(session_id: str) -> dict[str, Any]:
    """读取某会话当前状态（历史消息 / 摘要 / 画像），给前端右侧面板用。"""
    graph = get_graph()
    snapshot = graph.get_state({"configurable": {"thread_id": session_id}})
    values = snapshot.values or {}
    return {
        "session_id": session_id,
        "messages": [
            {"role": "user" if isinstance(m, HumanMessage) else "assistant",
             "content": str(m.content)}
            for m in (values.get("messages") or [])
        ],
        "summary": values.get("summary") or "",
        "attempts": int(values.get("attempts", 0) or 0),
        "intent": values.get("intent") or "",
        "profile": values.get("profile") or {},
    }
