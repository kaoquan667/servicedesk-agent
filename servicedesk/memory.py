"""记忆系统的两块拼图。

1. 短期记忆：LangGraph checkpointer 按 thread_id（会话 ID）保存 messages。
   `summarize_old` 在消息过多时把较早的几轮压成一段摘要文字，
   recall 节点再用 RemoveMessage 把它们从状态里删掉 —— 原文不必一直背着。
2. 长期记忆：db.profiles 表按 user_id 保存画像（工号、姓名、部门、事实），
   跨会话生效。用户只要说过一次「我是 E1001」，下次新开窗口也认得他。
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage

from servicedesk import db


def summarize_old(old_messages: list[AnyMessage], prev_summary: str = "") -> str:
    """离线滚动摘要：保留每轮的用户诉求与回答要点，截断到约 280 字。"""
    parts: list[str] = []
    for msg in old_messages:
        content = str(getattr(msg, "content", "")).strip().replace("\n", " ")
        if not content:
            continue
        if isinstance(msg, HumanMessage):
            parts.append(f"用户问「{content[:40]}」")
        elif isinstance(msg, AIMessage):
            parts.append(f"助手答「{content[:40]}」")
    joined = "；".join(parts)
    summary = f"{prev_summary}；{joined}" if prev_summary else joined
    if len(summary) > 280:
        summary = "…" + summary[-280:]
    return summary


def remember_employee(user_id: str, emp_id: str) -> dict:
    """把用户自报的工号写进长期记忆，并顺手带上姓名/部门方便下次直接称呼。"""
    employee = db.find_employee(emp_id)
    facts: dict = {}
    if employee:
        facts = {"name": employee["name"], "dept": employee["dept"],
                 "email": employee["email"]}
    return db.save_profile(user_id, emp_id=emp_id, facts=facts)


def load_profile(user_id: str) -> dict:
    return db.get_profile(user_id)
