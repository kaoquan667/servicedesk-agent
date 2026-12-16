"""闲聊 / 澄清两个小节点。

chat_agent：打招呼、感谢，以及「我是 E1001」这类自我介绍 —— 后者已经在路由节点
写进长期记忆，这里只负责确认，让用户知道下次不用再报工号。
clarify_agent：没听懂时给出示例并 +1 计数；连续两次没听懂会在条件边改道转人工。
"""
from __future__ import annotations

from servicedesk import rules, trace
from servicedesk.agents.base import Stopwatch, last_user_text
from servicedesk.tools import run_tool

_HELP = ("我是 IT 服务台智能助手，可以帮你：① 设备/网络/邮箱故障报障 ② 查询工单进度 "
         "③ 申请系统权限 ④ 解答 IT 制度与操作问题。需要人工时直接说「转人工」。")


def chat_agent_node(state: dict) -> dict:
    sw = Stopwatch()
    text = last_user_text(state)
    slots = state.get("slots") or {}
    emp_id = state.get("emp_id") or ""

    if slots.get("emp_id") or rules.is_emp_statement(text):
        employee = run_tool("chat_agent", "find_employee", emp_id=emp_id) if emp_id else None
        if employee and "error" not in employee:
            answer = (f"好的，已记住您的工号 {emp_id}（{employee['name']}，{employee['dept']}）。"
                      "之后直接说需求就行，不用再报工号。")
        else:
            answer = f"已记下工号 {emp_id}，但系统里没有查到这位员工，请确认一下工号是否正确。"
    elif any(k in text for k in ("你是谁", "你能做什么", "你会什么", "你可以做什么", "帮助", "help")):
        answer = _HELP
    elif any(k in text for k in ("谢谢", "感谢", "多谢")):
        answer = "不客气，还有其他 IT 问题随时找我。"
    elif any(k in text for k in ("再见", "拜拜")):
        answer = "再见，祝你工作顺利！"
    else:
        answer = "你好！我是 IT 服务台智能助手，请告诉我你遇到了什么问题（报障、查工单、申请权限或咨询制度）。"
    trace.record("node", "chat_agent", ms=sw.ms())
    return {"answer": answer, "citations": [], "attempts": 0}


def clarify_agent_node(state: dict) -> dict:
    sw = Stopwatch()
    attempts = int(state.get("attempts", 0)) + 1
    answer = ("抱歉，我没太理解你的意思。可以这样描述：①「我的电脑蓝屏了」报障 "
              "②「查一下我的工单」查进度 ③「申请 VPN 权限」申请权限 "
              "④「VPN 连不上怎么办」咨询制度。")
    trace.record("node", "clarify_agent", attempts=attempts, ms=sw.ms())
    return {"answer": answer, "citations": [], "attempts": attempts}
