"""用 LangGraph 组装多智能体流程图。

拓扑（不是画着好看，是数据依赖决定的）：

    START → recall（读长期记忆 / 压缩历史）
              ↓
            route（意图识别 + 槽位）
     ┌──────┬──────┬───────┬─────────┬────────┬─────────┐
     ▼      ▼      ▼       ▼         ▼        ▼         ▼
  ticket status  access knowledge  chat   clarify   handoff
     │      │      │       │         │        │         │
     │      │      ├─需审批─┐        ├─未命中──┐         │
     │      │      ▼        ▼        ▼         ▼         │
     │      │   handoff_agent ◄────────────────┘         │
     ▼      ▼      ▼       ▼         ▼        ▼         ▼
                         END
- 条件边 route：按 intent 分派；clarify 连续两次没听懂直接改道 handoff。
- 条件边 access / knowledge：节点失败或未命中时改道 handoff。
"""
from __future__ import annotations

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import RemoveMessage

from servicedesk import config, memory, trace
from servicedesk.agents.access_agent import access_agent_node
from servicedesk.agents.chat_agent import chat_agent_node, clarify_agent_node
from servicedesk.agents.handoff_agent import handoff_agent_node
from servicedesk.agents.knowledge_agent import knowledge_agent_node
from servicedesk.agents.router import route_node
from servicedesk.agents.status_agent import status_agent_node
from servicedesk.agents.ticket_agent import ticket_agent_node
from servicedesk.state import AgentState

ROUTE_TARGETS = {
    "ticket": "ticket_agent",
    "status": "status_agent",
    "access": "access_agent",
    "knowledge": "knowledge_agent",
    "chat": "chat_agent",
    "clarify": "clarify_agent",
    "handoff": "handoff_agent",
}


def recall_node(state: AgentState) -> dict:
    """每轮入口：读长期记忆画像、重置本轮字段、必要时压缩上下文。"""
    messages = state.get("messages") or []
    profile = memory.load_profile(state.get("user_id") or "")
    out: dict = {
        "profile": profile,
        "intent": "",
        "slots": {},
        "emp_id": "",
        "answer": "",
        "citations": [],
        "handoff_requested": False,
        "handoff_reason": "",
        "handoff_id": "",
        "route_source": "",
    }

    # 短期记忆压缩：超过阈值时把较早的消息压成摘要，再从状态里删掉原文
    if len(messages) > config.COMPRESS_AFTER:
        keep = config.KEEP_MESSAGES
        old, recent = messages[:-keep], messages[-keep:]
        out["summary"] = memory.summarize_old(old, state.get("summary") or "")
        out["messages"] = [
            RemoveMessage(id=m.id) for m in old if getattr(m, "id", None)
        ]
        trace.record("memory", "compress", before=len(messages), after=len(recent))

    trace.record("node", "recall", profile_emp=profile.get("emp_id"))
    return out


def _after_route(state: AgentState) -> str:
    intent = state.get("intent") or "clarify"
    # 澄清分流：上一轮已经没听懂一次（attempts>=1），本轮又没听懂 → 改道转人工
    if intent == "clarify" and int(state.get("attempts", 0)) >= config.CLARIFY_LIMIT - 1:
        return "handoff_agent"
    return ROUTE_TARGETS.get(intent, "clarify_agent")


def respond_node(state: AgentState) -> dict:
    """把本轮最终回答写回 messages，供 checkpointer 持久化与下一轮历史使用。"""
    return {"messages": [AIMessage(content=state.get("answer") or "")]}


def _need_handoff(state: AgentState) -> str:
    return "handoff_agent" if state.get("handoff_requested") else "respond"

def build_graph(checkpointer=None):
    graph = StateGraph(AgentState)

    graph.add_node("recall", recall_node)
    graph.add_node("route", route_node)
    graph.add_node("ticket_agent", ticket_agent_node)
    graph.add_node("status_agent", status_agent_node)
    graph.add_node("access_agent", access_agent_node)
    graph.add_node("knowledge_agent", knowledge_agent_node)
    graph.add_node("chat_agent", chat_agent_node)
    graph.add_node("clarify_agent", clarify_agent_node)
    graph.add_node("handoff_agent", handoff_agent_node)
    graph.add_node("respond", respond_node)

    graph.add_edge(START, "recall")
    graph.add_edge("recall", "route")

    route_map = {target: target for target in ROUTE_TARGETS.values()}
    graph.add_conditional_edges("route", _after_route, route_map)

    handoff_map = {"handoff_agent": "handoff_agent", "respond": "respond"}
    graph.add_conditional_edges("access_agent", _need_handoff, handoff_map)
    graph.add_conditional_edges("knowledge_agent", _need_handoff, handoff_map)

    for node in ("ticket_agent", "status_agent", "chat_agent", "clarify_agent",
                 "handoff_agent"):
        graph.add_edge(node, "respond")
    graph.add_edge("respond", END)

    return graph.compile(checkpointer=checkpointer)


def make_default_graph():
    return build_graph(checkpointer=InMemorySaver())
