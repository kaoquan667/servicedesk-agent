"""路由节点：意图识别 + 槽位抽取 + 工号写入长期记忆。

它是整张图的唯一入口，决定后面走哪个专家节点（条件边）。
意图只有 7 个：ticket / status / access / knowledge / chat / clarify / handoff。
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from servicedesk import config, llm, memory, trace
from servicedesk.agents.base import Stopwatch, last_user_text


def route_node(state: dict) -> dict:
    sw = Stopwatch()
    text = last_user_text(state)
    messages = state.get("messages") or []
    history = "\n".join(
        f"{'用户' if isinstance(m, HumanMessage) else '助手'}: {str(m.content)[:60]}"
        for m in messages[-9:-1]
    )
    routed = llm.route(text, history)
    intent: str = routed["intent"]
    slots: dict = dict(routed.get("slots") or {})

    profile = dict(state.get("profile") or {})
    # 槽位里出现工号 → 写入长期记忆（下次换会话也认得）
    if slots.get("emp_id"):
        profile = memory.remember_employee(state.get("user_id") or "", slots["emp_id"])
    emp_id = slots.get("emp_id") or profile.get("emp_id") or ""

    out = {
        "intent": intent,
        "slots": slots,
        "emp_id": emp_id,
        "profile": profile,
        "route_source": routed.get("source", "rule"),
    }
    # clarify 的改道判断放在条件边里；这里先把"连续没听懂"的计数带过去
    if intent == "clarify" and int(state.get("attempts", 0)) >= config.CLARIFY_LIMIT - 1:
        out["handoff_reason"] = "连续两次未能理解用户意图"

    trace.record(
        "route", intent=intent,
        source=routed.get("source", "rule"),
        emp_id=emp_id or None,
        slots=slots or None,
        ms=sw.ms(),
    )
    return out
