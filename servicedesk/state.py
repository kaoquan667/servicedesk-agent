"""LangGraph 图状态（TypedDict）。

messages 用 add_messages 归并器：每个节点追加的消息会累加到列表尾部，
而不是覆盖前面的历史；配合 checkpointer 按 thread_id 自动持久化。

其余字段都是「每轮覆盖」的普通字段；节点只返回自己要改的键。
"""
from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    # ---- 跨轮持久（checkpointer 保存） ----
    messages: Annotated[list[AnyMessage], add_messages]
    summary: str                    # 早期对话的滚动摘要
    attempts: int                   # 连续没听懂的次数
    user_id: str
    session_id: str

    # ---- 每轮重置 ----
    profile: dict[str, Any]         # 长期记忆画像
    emp_id: str                     # 本轮识别出的工号（槽位优先，其次画像）
    intent: str
    slots: dict[str, Any]           # 工号 / 工单号 / 目标系统
    route_source: str               # rule / llm
    answer: str
    citations: list[dict]
    handoff_requested: bool
    handoff_reason: str
    handoff_id: str
