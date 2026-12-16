"""权限专家：查重 → 判风险等级 → 普通权限自动开通 / 高危权限转人工审批。

「哪些系统是高危」是业务硬规则，写在代码常量里而不是提示词里：
安全阈值不能依赖模型自觉。
"""
from __future__ import annotations

from servicedesk import trace
from servicedesk.agents.base import Stopwatch, last_user_text
from servicedesk.tools import run_tool

HIGH_RISK_SYSTEMS = {"生产数据库", "财务系统", "生产服务器"}
SUPPORTED_SYSTEMS = "VPN、GitLab、云盘、邮箱（普通权限）以及生产数据库、财务系统、生产服务器（高危权限）"


def access_agent_node(state: dict) -> dict:
    sw = Stopwatch()
    text = last_user_text(state)
    slots = dict(state.get("slots") or {})
    emp_id = state.get("emp_id") or ""
    system = slots.get("system") or ""

    if not system:
        answer = f"请问您要申请哪个系统的权限？目前支持：{SUPPORTED_SYSTEMS}。"
        trace.record("node", "access_agent", need="system", ms=sw.ms())
        return {"answer": answer, "citations": []}

    if not emp_id:
        answer = "请提供您的工号（例如 E1001），我来为您提交权限申请。"
        trace.record("node", "access_agent", need="emp_id", ms=sw.ms())
        return {"answer": answer, "citations": []}

    employee = run_tool("access_agent", "find_employee", emp_id=emp_id)
    if not employee or "error" in employee:
        answer = f"没有找到工号 {emp_id}，请核对后重新发送（例如 E1001）。"
        return {"answer": answer, "citations": []}

    existing = run_tool("access_agent", "check_access", emp_id=emp_id, system=system)
    if existing and "error" not in existing:
        answer = (f"{employee['name']}（{emp_id}）已拥有「{system}」权限"
                  f"（开通时间 {existing['granted_at']}），无需重复申请。")
        trace.record("node", "access_agent", system=system, result="already_granted", ms=sw.ms())
        return {"answer": answer, "citations": [], "attempts": 0}

    if system in HIGH_RISK_SYSTEMS:
        req = run_tool(
            "access_agent", "create_access_request",
            emp_id=emp_id, system=system, reason=text, risk_level="high",
            status="待主管审批",
        )
        if "error" in req:
            return {"answer": "权限申请系统暂时不可用，请稍后再试。", "citations": []}
        slots["request_id"] = req["request_id"]
        slots["system"] = system
        trace.record("node", "access_agent", system=system, result="high_risk_handoff",
                     request_id=req["request_id"], ms=sw.ms())
        return {
            "answer": "",
            "slots": slots,
            "citations": [],
            "handoff_requested": True,
            "handoff_reason": f"高危权限「{system}」需主管与系统负责人审批",
            "attempts": 0,
        }

    req = run_tool(
        "access_agent", "create_access_request",
        emp_id=emp_id, system=system, reason=text, risk_level="low", status="已通过",
    )
    if "error" in req:
        return {"answer": "权限申请系统暂时不可用，请稍后再试。", "citations": []}
    run_tool("access_agent", "grant_access", emp_id=emp_id, system=system)
    answer = (
        f"已为{employee['name']}（{emp_id}）开通「{system}」权限"
        f"（申请单 {req['request_id']}）。普通权限自动审批通过，即时生效，无需主管审批。"
    )
    trace.record("node", "access_agent", system=system, result="auto_granted",
                 request_id=req["request_id"], ms=sw.ms())
    return {"answer": answer, "citations": [], "attempts": 0}
