"""知识问答专家（RAG）：检索 → 置信度判断 → 生成或抽取 → 附引用。

没查到（coverage/score 不达标）时不硬编答案，而是把 handoff_requested 置 True，
由图的条件边改道到 handoff_agent 转人工 —— 这是「不知道就说不知道」的落地方式。
"""
from __future__ import annotations

from servicedesk import config, llm, trace
from servicedesk.agents.base import Stopwatch, last_user_text
from servicedesk.rag.index import extractive_answer, is_confident
from servicedesk.tools import run_tool


def knowledge_agent_node(state: dict) -> dict:
    sw = Stopwatch()
    question = last_user_text(state)
    hits = run_tool("knowledge_agent", "search_kb", query=question, k=config.RAG_TOP_K)
    if not isinstance(hits, list):
        hits = []

    if not is_confident(question, hits):
        trace.record("node", "knowledge_agent", hit=False, ms=sw.ms())
        return {
            "answer": "",
            "citations": [],
            "handoff_requested": True,
            "handoff_reason": "知识库未命中，无法回答该问题",
            "attempts": 0,
        }

    top = hits[0]
    generated = llm.answer_knowledge(question, hits)
    if generated:
        answer = generated
        if "《" not in answer:  # 远程生成时补上出处
            answer = f"{answer}（来源：《{top['chunk'].doc}》· {top['chunk'].section}）"
        mode = "llm"
    else:
        answer = extractive_answer(question, top)
        mode = "extractive"

    citations = [
        {"doc": h["chunk"].doc, "section": h["chunk"].section,
         "score": h["score"], "coverage": h["coverage"]}
        for h in hits[:2]
    ]
    trace.record("node", "knowledge_agent", hit=True, mode=mode,
                 top_doc=top["chunk"].doc, top_section=top["chunk"].section,
                 score=top["score"], coverage=top["coverage"], ms=sw.ms())
    return {"answer": answer, "citations": citations, "attempts": 0}
