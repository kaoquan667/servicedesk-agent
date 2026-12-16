"""转人工节点：把会话上下文打包成一张人工单，并按触发原因给出不同话术。

触发来源有四种（由路由条件边或专家节点的 handoff_requested 决定）：
1. 用户明确要求人工/投诉；
2. 高危权限申请（access_agent 置位）；
3. 知识库未命中（knowledge_agent 置位）；
4. 连续两次没听懂（路由条件边改道）。
"""
from __future__ import annotations

from langchain_core.messages import HumanMessage

from servicedesk import trace
from servicedesk.agents.base import Stopwatch, last_user_text
from servicedesk.tools import run_tool


def _recent_dialog(state: dict, limit: int = 4) -> str:
    lines = []
    for msg in (state.get("messages") or [])[-limit:]:
        role = "用户" if isinstance(msg, HumanMessage) else "助手"
        lines.append(f"{role}: {str(msg.content)[:80]}")
    return " | ".join(lines)


def handoff_agent_node(state: dict) -> dict:
    sw = Stopwatch()
    intent = state.get("intent") or ""
    slots = state.get("slots") or {}
    reason = state.get("handoff_reason") or ""

    if not reason:
        reason = {
            "handoff": "用户明确要求人工",
            "knowledge": "知识库未命中，无法回答该问题",
            "access": "高危权限申请需人工审批",
            "clarify": "连续两次未能理解用户意图",
        }.get(intent, "用户请求人工协助")

    created = run_tool(
        "handoff_agent", "create_handoff",
        session_id=state.get("session_id") or "",
        user_id=state.get("user_id") or "",
        emp_id=state.get("emp_id") or None,
        reason=reason,
        summary=_recent_dialog(state),
    )
    handoff_id = created.get("handoff_id", "") if isinstance(created, dict) else ""

    if "高危权限" in reason:
        system = slots.get("system") or ""
        request_id = slots.get("request_id") or ""
        answer = (
            f"「{system}」属于高危权限，需直属主管与系统负责人双重审批；"
            f"已提交申请单 {request_id}，并转交 IT 安全管理员跟进（人工单号 {handoff_id}），"
            "审批周期约 2 个工作日。"
        )
    elif intent == "handoff":
        answer = (
            f"已为您转接人工坐席（人工单号 {handoff_id}），当前排队 2 位，预计 3 分钟内接入；"
            "人工服务时间为工作日 9:00-18:00。"
        )
    elif intent == "knowledge":
        answer = (
            f"知识库暂时没有检索到可直接回答的内容，已为您转人工坐席（人工单号 {handoff_id}），"
            "请稍候，坐席会第一时间回复你。"
        )
    elif intent == "clarify":
        answer = (
            f"抱歉，连续两次没能准确理解你的需求，已为您转接人工坐席（人工单号 {handoff_id}）。"
        )
    else:
        answer = f"已为您转交人工坐席（人工单号 {handoff_id}），请稍候。"

    trace.record("node", "handoff_agent", reason=reason, handoff_id=handoff_id,
                 intent=intent, ms=sw.ms())
    return {
        "answer": answer,
        "handoff_id": handoff_id,
        "handoff_requested": True,
        "handoff_reason": reason,
        "citations": [],
        "attempts": 0,
    }
