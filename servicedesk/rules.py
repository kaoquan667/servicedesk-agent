"""离线确定性 NLU：意图识别 + 槽位抽取（工号 / 工单号 / 目标系统 / 故障类别）。

没有配置大模型时由它负责路由与槽位；配置了模型后它仍然负责：
1. 模型调用失败时的降级；
2. 工号、工单号这类强格式槽位的正则兜底（模型偶尔会漏抽）。
"""
from __future__ import annotations

import re

INTENTS = ("ticket", "status", "access", "knowledge", "chat", "clarify", "handoff")

EMP_RE = re.compile(r"(?<![A-Za-z0-9])[Ee](\d{4})(?!\d)")
TICKET_RE = re.compile(r"TK-\d{8}-\d{3}", re.IGNORECASE)

# 系统别名 → 标准名（顺序有意义：先长后短，避免「服务器」吃掉「生产服务器」）
SYSTEM_ALIASES: list[tuple[str, tuple[str, ...]]] = [
    ("生产数据库", ("生产数据库", "生产库", "数据库")),
    ("生产服务器", ("生产服务器", "服务器")),
    ("财务系统", ("财务系统", "财务")),
    ("GitLab", ("gitlab", "git")),
    ("VPN", ("vpn",)),
    ("云盘", ("云盘", "网盘")),
    ("邮箱", ("邮箱", "邮件")),
]

# 故障类别（顺序：先具体后笼统）
CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("VPN", ("vpn",)),
    ("邮箱", ("邮箱", "邮件", "outlook", "foxmail")),
    ("打印机", ("打印",)),
    ("网络", ("wifi", "wi-fi", "无线", "网络", "网线", "断网", "上网", "掉线", "网口")),
    ("电脑", ("电脑", "笔记本", "macbook", "thinkpad", "matebook", "蓝屏", "黑屏",
             "死机", "开不了机", "无法开机", "键盘", "屏幕", "电池", "显示器", "主机",
             "卡死", "很卡", "闪退", "风扇")),
]

URGENT_WORDS = ("所有人", "全部门", "整个部门", "全员", "多人", "无法工作", "都没法工作",
                "都没法用", "核心业务", "紧急")

HANDOFF_WORDS = ("转人工", "人工客服", "人工服务", "找人工", "叫人工", "接人工", "投诉")

CHAT_WORDS = {
    "你好", "您好", "hi", "hello", "嗨", "在吗", "在不在", "早上好", "上午好", "下午好",
    "晚上好", "谢谢", "感谢", "多谢", "再见", "拜拜", "你是谁", "你能做什么", "你会什么",
    "你可以做什么", "帮助", "help",
}
CHAT_PREFIXES = ("你好", "您好", "嗨", "hello", "hi", "在吗", "谢谢", "感谢", "再见",
                 "拜拜", "早上好", "下午好", "晚上好")

QUESTION_WORDS = ("怎么", "如何", "是什么", "什么", "多久", "多少", "几年", "几号", "流程",
                  "步骤", "规定", "制度", "政策", "标准", "时效", "能不能", "是否",
                  "可以吗", "有效期", "保修", "清单", "规则", "sla", "要求", "多久")

TICKET_WORDS = ("坏了", "报修", "报障", "蓝屏", "黑屏", "死机", "开不了机", "打不开",
                "连不上", "上不了", "收不到", "发不出", "卡死", "很卡", "闪退", "没反应",
                "不能用", "用不了", "无法使用", "无法连接", "掉线", "断网", "故障",
                "坏掉", "不亮", "没信号", "无法开机")

STATUS_WORDS = ("工单进度", "工单状态", "工单到哪", "查工单", "查一下工单", "查下工单",
                "我的工单", "工单怎么样", "工单处理", "工单查询", "未完成的工单",
                "未完成工单", "待处理的工单", "待处理工单", "还有哪些工单", "工单列表")

ACCESS_WORDS = ("权限", "开通账号", "申请账号", "授权")


def _extract_system(text: str) -> str | None:
    low = text.lower()
    for canonical, aliases in SYSTEM_ALIASES:
        for alias in aliases:
            if alias in low:
                return canonical
    return None


def extract_slots(text: str) -> dict:
    slots: dict = {}
    m = EMP_RE.search(text)
    if m:
        slots["emp_id"] = "E" + m.group(1)
    m = TICKET_RE.search(text)
    if m:
        slots["ticket_id"] = m.group(0).upper()
    system = _extract_system(text)
    if system:
        slots["system"] = system
    return slots


def detect_category(text: str) -> str:
    low = text.lower()
    for category, kws in CATEGORY_KEYWORDS:
        if any(k in low for k in kws):
            return category
    return "其他"


def is_urgent(text: str) -> bool:
    return any(k in text for k in URGENT_WORDS)


def _squash(text: str) -> str:
    return re.sub(r"[\s!！。.~～?？,，、]", "", text)


def is_emp_statement(text: str) -> bool:
    """「我是 E1001」「我的工号是 E1001」这类自我介绍。"""
    if not EMP_RE.search(text):
        return False
    rest = _squash(text)
    rest = EMP_RE.sub("", rest)
    rest = re.sub(r"(我是|我的工号是|我工号是|工号是|工号|我叫|我的工号|在|了)", "", rest)
    return rest == ""


def rule_route(text: str) -> dict:
    """返回 {intent, slots, reason}；reason 只在转人工/澄清等场景填写。"""
    t = (text or "").strip()
    low = t.lower()
    slots = extract_slots(t)

    if not t:
        return {"intent": "clarify", "slots": slots, "reason": "空消息"}

    if any(k in t for k in HANDOFF_WORDS):
        return {"intent": "handoff", "slots": slots, "reason": "用户明确要求人工"}

    if is_emp_statement(t):
        return {"intent": "chat", "slots": slots, "reason": ""}

    squashed = _squash(t)
    if squashed.lower() in CHAT_WORDS or (
        len(squashed) <= 6 and any(squashed.lower().startswith(p) for p in CHAT_PREFIXES)
    ):
        return {"intent": "chat", "slots": slots, "reason": ""}

    if slots.get("ticket_id") or any(k in t for k in STATUS_WORDS):
        return {"intent": "status", "slots": slots, "reason": ""}

    is_howto = any(k in t for k in ("怎么", "如何", "流程", "步骤", "多久", "多少", "几年",
                                     "规定", "制度", "政策", "标准", "时效"))

    if (not is_howto) and (
        "权限" in t
        or any(k in t for k in ACCESS_WORDS)
        or ("申请" in t and slots.get("system"))
    ):
        return {"intent": "access", "slots": slots, "reason": ""}

    if is_howto or any(k in t for k in QUESTION_WORDS):
        return {"intent": "knowledge", "slots": slots, "reason": ""}

    if any(k in t for k in TICKET_WORDS):
        return {"intent": "ticket", "slots": slots, "reason": ""}

    return {"intent": "clarify", "slots": slots, "reason": "未识别意图"}
