"""六个专家节点与工具白名单的行为测试（离线模式）。"""
import pytest

from servicedesk import db, service
from servicedesk.tools import run_tool


def _chat(message, session="s1", user="u1"):
    return service.chat(session, user, message)


def test_ticket_normal_creates_p2_ticket(env):
    r = _chat("E1001 的 MacBook 连不上 WiFi 了")
    assert r["intent"] == "ticket"
    assert "TK-2026" in r["answer"] and "P2" in r["answer"]
    assert "MacBook Pro 14" in r["answer"]
    tickets = db.list_open_tickets("E1001")
    assert any(t["category"] == "网络" and t["priority"] == "P2" for t in tickets)


def test_ticket_urgent_creates_p1(env):
    r = _chat("E1002 的电脑蓝屏了，整个部门都没法工作了")
    assert "P1" in r["answer"] and "15 分钟内响应" in r["answer"]
    assert db.list_open_tickets("E1002")[0]["priority"] == "P1"


def test_ticket_without_emp_asks_for_emp_id(env):
    before = {t["ticket_id"] for t in db.list_open_tickets("E1001")}
    r = _chat("我的电脑坏了，帮我报修")
    assert r["intent"] == "ticket"
    assert "工号" in r["answer"]
    # 没有工号时不应该凭空建单
    assert {t["ticket_id"] for t in db.list_open_tickets("E1001")} == before


def test_access_normal_auto_granted(env):
    assert db.check_access("E1001", "GitLab") is None
    r = _chat("E1001 申请 GitLab 权限")
    assert r["intent"] == "access" and r["handoff"] is False
    assert "自动审批通过" in r["answer"]
    assert db.check_access("E1001", "GitLab") is not None


def test_access_duplicate_not_reapplied(env):
    r = _chat("E1002 申请财务系统权限")
    assert "无需重复申请" in r["answer"]
    assert r["handoff"] is False


def test_access_high_risk_goes_to_handoff(env):
    r = _chat("E1003 申请生产数据库权限")
    assert r["intent"] == "access"
    assert r["handoff"] is True and r["handoff_id"].startswith("HF-")
    assert "双重审批" in r["answer"] and "REQ-2026" in r["answer"]
    # 高危权限不能被自动开通
    assert db.check_access("E1003", "生产数据库") is None
    reasons = [h["reason"] for h in db.list_handoffs()]
    assert any("高危权限" in x for x in reasons)


def test_status_by_ticket_id_and_not_found(env):
    r = _chat("TK-20261210-001 现在什么进度？")
    assert r["intent"] == "status" and "处理中" in r["answer"] and "陈工" in r["answer"]
    r = _chat("帮我查一下 TK-20261299-999")
    assert "未找到" in r["answer"]


def test_status_without_emp_or_ticket_asks(env):
    r = _chat("我的工单进度怎么样了")
    assert r["intent"] == "status"
    assert "工单号" in r["answer"] or "工号" in r["answer"]


def test_knowledge_answer_has_citation(env):
    r = _chat("VPN 连接超时怎么办？")
    assert r["intent"] == "knowledge" and r["handoff"] is False
    assert r["citations"] and r["citations"][0]["doc"] == "VPN 远程接入"
    assert "根据《VPN 远程接入》" in r["answer"]


def test_knowledge_miss_hands_off(env):
    r = _chat("食堂今天午餐吃什么")
    assert r["intent"] == "knowledge"
    assert r["handoff"] is True
    assert "知识库" in r["answer"] and r["citations"] == []


def test_explicit_handoff_creates_record(env):
    r = _chat("转人工，我要投诉")
    assert r["intent"] == "handoff" and r["handoff"] is True
    assert r["handoff_id"].startswith("HF-2026")
    handoff = db.list_handoffs()[0]
    assert handoff["handoff_id"] == r["handoff_id"]
    assert "用户明确要求人工" in handoff["reason"]


def test_clarify_twice_hands_off(env):
    first = _chat("asdfghjkl")
    assert first["intent"] == "clarify" and first["handoff"] is False
    assert first["attempts"] == 1
    second = _chat("？？？")
    assert second["intent"] == "clarify" and second["handoff"] is True
    assert second["attempts"] == 0


def test_success_resets_attempts(env):
    assert _chat("asdfghjkl")["attempts"] == 1
    ok = _chat("你好")
    assert ok["attempts"] == 0
    # 计数清零后，再没听懂一次不会直接转人工
    again = _chat("完全听不懂的一句话")
    assert again["intent"] == "clarify" and again["handoff"] is False


def test_tool_whitelist_blocks_cross_agent_calls(env):
    with pytest.raises(PermissionError):
        run_tool("knowledge_agent", "create_ticket", emp_id="E1001",
                 category="其他", description="x")
    with pytest.raises(PermissionError):
        run_tool("ticket_agent", "create_handoff", session_id="s", user_id="u",
                 emp_id=None, reason="x", summary="x")
