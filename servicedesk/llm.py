"""模型接入（可选）：OpenAI 兼容的 /chat/completions。

两种模式对上层完全一致：
- 离线（默认）：意图识别走 rules.rule_route，知识回答走抽取式摘要；不需要任何 API Key。
- 远程（配置了 LLM_BASE_URL + LLM_API_KEY）：意图识别与知识回答交给模型，
  任何一步失败都自动降级回离线实现，并在轨迹里记一条 guard 事件。

注意：是否转人工、是否高危权限、工单优先级这些**硬规则永远走代码**，
不交给模型自由发挥（详见 agents 目录注释）。
"""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from servicedesk import config, rules, trace

_SYSTEM_ROUTER = """你是 IT 服务台的意图路由器。根据用户最新一句话判断意图，只输出 JSON。
intent 只能是以下之一：
- ticket: 设备/网络/邮箱/打印机等故障报修
- status: 查询已有工单进度
- access: 申请或开通系统权限
- knowledge: 咨询制度、流程、操作指引（包括「怎么/如何/多久/什么」类问题）
- chat: 打招呼、感谢、自我介绍（如「我是 E1001」）
- clarify: 信息不足或无法理解
- handoff: 用户明确要求人工或投诉
输出格式：{"intent": "...", "emp_id": "E1001 或 null", "system": "VPN/GitLab/云盘/邮箱/生产数据库/财务系统/生产服务器 或 null"}
"""

_SYSTEM_KB = """你是企业 IT 服务台的知识问答助手。只能依据给定资料回答，不得编造。
回答不超过 80 字，先给结论再给依据；资料不足时直接说「资料中没有相关说明」。
"""


def _extract_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("模型未返回 JSON")
    return json.loads(match.group(0))


def _chat(messages: list[dict], temperature: float = 0.0) -> str:
    url = f"{config.LLM_BASE_URL}/chat/completions"
    resp = httpx.post(
        url,
        headers={"Authorization": f"Bearer {config.LLM_API_KEY}"},
        json={"model": config.LLM_MODEL, "messages": messages,
              "temperature": temperature},
        timeout=config.LLM_TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def route(text: str, history_text: str = "") -> dict[str, Any]:
    """意图识别：远程优先，失败/非法输出降级到规则。"""
    rule = rules.rule_route(text)
    if not config.remote_llm_configured():
        return {**rule, "source": "rule"}
    try:
        content = _chat([
            {"role": "system", "content": _SYSTEM_ROUTER},
            {"role": "user", "content": (f"最近对话：\n{history_text}\n\n" if history_text else "")
                                        + f"用户最新消息：{text}"},
        ])
        data = _extract_json(content)
        intent = str(data.get("intent", "")).strip().lower()
        if intent not in rules.INTENTS:
            raise ValueError(f"非法 intent: {intent}")
        slots = dict(rule["slots"])
        if data.get("emp_id"):
            slots["emp_id"] = str(data["emp_id"]).upper()
        if data.get("system"):
            slots["system"] = str(data["system"])
        return {"intent": intent, "slots": slots,
                "reason": rule.get("reason", ""), "source": "llm"}
    except Exception as exc:  # 网络/解析/超时任何问题都不影响主流程
        trace.record("guard", "llm_route_fallback", error=str(exc)[:120])
        return {**rule, "source": "rule"}


def answer_knowledge(question: str, hits: list[dict]) -> str | None:
    """知识问答生成：远程模式下由模型基于检索片段作答；失败返回 None 由调用方降级。"""
    if not config.remote_llm_configured():
        return None
    context = "\n\n".join(
        f"【{h['chunk'].doc} · {h['chunk'].section}】\n{h['chunk'].body}" for h in hits
    )
    try:
        text = _chat([
            {"role": "system", "content": _SYSTEM_KB},
            {"role": "user", "content": f"资料：\n{context}\n\n问题：{question}"},
        ]).strip()
        return text or None
    except Exception as exc:
        trace.record("guard", "llm_answer_fallback", error=str(exc)[:120])
        return None
