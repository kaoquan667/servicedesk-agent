"""报障专家：查员工/设备 → 判定优先级 → 建工单。

优先级由代码规则决定（涉及多人/无法工作 → P1，否则 P2），不交给模型猜。
"""
from __future__ import annotations

from servicedesk import rules, trace
from servicedesk.agents.base import Stopwatch, last_user_text
from servicedesk.tools import run_tool

SLA_TEXT = {
    "P1": "15 分钟内响应，预计 4 小时内解决",
    "P2": "1 小时内响应，1 个工作日内解决",
}


def ticket_agent_node(state: dict) -> dict:
    sw = Stopwatch()
    text = last_user_text(state)
    slots = state.get("slots") or {}
    emp_id = state.get("emp_id") or ""

    if not emp_id:
        answer = "为了帮您报障，请提供您的工号（例如 E1001），我马上为您创建工单。"
        trace.record("node", "ticket_agent", need="emp_id", ms=sw.ms())
        return {"answer": answer, "citations": []}

    employee = run_tool("ticket_agent", "find_employee", emp_id=emp_id)
    if not employee or "error" in employee:
        answer = f"没有找到工号 {emp_id}，请核对后重新发送（例如 E1001）。"
        trace.record("node", "ticket_agent", error="employee_not_found", ms=sw.ms())
        return {"answer": answer, "citations": []}

    devices = run_tool("ticket_agent", "list_devices", emp_id=emp_id)
    device = devices[0] if isinstance(devices, list) and devices and "error" not in devices[0] else None

    category = rules.detect_category(text)
    priority = "P1" if rules.is_urgent(text) else "P2"
    created = run_tool(
        "ticket_agent", "create_ticket",
        emp_id=emp_id, category=category, description=text, priority=priority,
    )
    if "error" in created:
        answer = "工单系统暂时不可用，请稍后再试，或直接说「转人工」由坐席代为登记。"
    else:
        dev_text = (f"{device['model']}（设备编号 {device['device_id']}，保修至 {device['warranty_until']}）"
                    if device else "系统内未登记名下设备")
        answer = (
            f"已为{employee['name']}（{emp_id}）创建报障工单 {created['ticket_id']}："
            f"类别「{category}」，优先级 {priority}，{SLA_TEXT[priority]}。"
            f"处理人：{created['assignee']}；设备：{dev_text}。"
        )
        trace.record("node", "ticket_agent",
                     ticket_id=created["ticket_id"], priority=priority,
                     category=category, ms=sw.ms())
    return {"answer": answer, "citations": [], "attempts": 0, "slots": slots}
