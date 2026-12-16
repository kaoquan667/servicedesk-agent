"""路由与槽位抽取（离线规则）单测。"""
import pytest

from servicedesk import rules


@pytest.mark.parametrize("text,intent", [
    ("你好", "chat"),
    ("我是 E1001", "chat"),
    ("E1001 的电脑蓝屏了", "ticket"),
    ("我的打印机打不开", "ticket"),
    ("TK-20261210-001 到哪了", "status"),
    ("帮我查一下我名下未完成的工单", "status"),
    ("E1001 申请 GitLab 权限", "access"),
    ("我想申请生产数据库权限", "access"),
    ("VPN 连接超时怎么办？", "knowledge"),
    ("域账号密码多久更换一次？", "knowledge"),
    ("转人工，我要投诉", "handoff"),
    ("asdfghjkl", "clarify"),
])
def test_rule_route_intents(text, intent):
    assert rules.rule_route(text)["intent"] == intent


def test_extract_slots():
    slots = rules.extract_slots("E1002 的工单 TK-20261210-001 是不是财务系统的问题")
    assert slots == {"emp_id": "E1002", "ticket_id": "TK-20261210-001", "system": "财务系统"}


def test_system_alias_longest_first():
    assert rules.extract_slots("申请生产服务器权限")["system"] == "生产服务器"
    assert rules.extract_slots("申请生产数据库权限")["system"] == "生产数据库"


def test_emp_id_requires_boundary():
    # 13 位数字中间不能截出 E + 4 位工号
    assert "emp_id" not in rules.extract_slots("编号 XE10015 的说明")


def test_category_and_urgent():
    assert rules.detect_category("VPN 连不上") == "VPN"
    assert rules.detect_category("Outlook 收不到邮件") == "邮箱"
    assert rules.detect_category("打印机卡纸了") == "打印机"
    assert rules.detect_category("MacBook 屏幕不亮") == "电脑"
    assert rules.is_urgent("整个部门都没法工作了") is True
    assert rules.is_urgent("我的电脑有点卡") is False
