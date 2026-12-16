"""工单进度专家：按工单号查单张；只有工号时列出名下未完成工单。"""
from __future__ import annotations

from servicedesk import trace
from servicedesk.agents.base import Stopwatch
from servicedesk.tools import run_tool


def status_agent_node(state: dict) -> dict:
    sw = Stopwatch()
    slots = state.get("slots") or {}
    emp_id = state.get("emp_id") or ""
    ticket_id = slots.get("ticket_id") or ""

    if ticket_id:
        ticket = run_tool("status_agent", "get_ticket", ticket_id=ticket_id)
        if not ticket or "error" in ticket:
            answer = f"未找到工单 {ticket_id}，请核对单号（格式如 TK-20261210-001）。"
        else:
            answer = (
                f"工单 {ticket['ticket_id']} 当前状态「{ticket['status']}」，"
                f"类别「{ticket['category']}」，优先级 {ticket['priority']}，"
                f"处理人 {ticket['assignee']}，最近更新 {ticket['updated_at']}。"
            )
            trace.record("node", "status_agent", ticket_id=ticket_id,
                         status=ticket["status"], ms=sw.ms())
    elif emp_id:
        rows = run_tool("status_agent", "list_open_tickets", emp_id=emp_id)
        if not rows or "error" in rows:
            answer = f"{emp_id} 名下暂无未完成的工单。"
        else:
            parts = [
                f"{r['ticket_id']}（{r['category']}·{r['status']}·处理人 {r['assignee']}）"
                for r in rows
            ]
            answer = f"{emp_id} 名下共有 {len(rows)} 张未完成工单：" + "；".join(parts) + "。"
            trace.record("node", "status_agent", emp_id=emp_id, count=len(rows), ms=sw.ms())
    else:
        answer = "请提供您的工单号（如 TK-20261210-001）或工号，我来帮您查询进度。"
        trace.record("node", "status_agent", need="ticket_id_or_emp", ms=sw.ms())

    return {"answer": answer, "citations": [], "attempts": 0}
