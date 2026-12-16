"""记忆系统与图结构测试：跨会话画像、短期压缩、checkpointer 隔离。"""
from servicedesk import config, db, service


def test_long_term_memory_across_sessions(env):
    first = service.chat("mem-a", "user-42", "我是 E1001")
    assert first["intent"] == "chat" and "E1001" in first["answer"]
    assert db.get_profile("user-42")["emp_id"] == "E1001"
    # 换一个新会话（新 thread_id），画像依然被读取
    second = service.chat("mem-b", "user-42", "帮我查一下我名下未完成的工单")
    assert second["intent"] == "status"
    assert "TK-20261210-001" in second["answer"] and "E1001" in second["answer"]


def test_long_term_memory_isolated_between_users(env):
    service.chat("s-a", "alice", "我是 E1001")
    r = service.chat("s-b", "bob", "帮我查一下我名下未完成的工单")
    assert "工单号" in r["answer"] or "工号" in r["answer"]
    assert "名下" not in r["answer"]      # 不能把 alice 的工号/工单泄露给 bob


def test_short_term_memory_and_summary_compression(env):
    last = {}
    # 第 7 轮：已有 12 条消息 + 新提问 1 条 = 13 > COMPRESS_AFTER(12) → 触发压缩
    for i in range(7):
        last = service.chat("compress-1", "u-comp", f"你好{i}")
    kinds = [(e["kind"], e.get("name")) for e in last["trace"]]
    assert ("memory", "compress") in kinds
    assert last["summary"]
    assert "用户问" in last["summary"] and "助手答" in last["summary"]
    assert len(last["messages"]) <= config.COMPRESS_AFTER + 2


def test_checkpointer_keeps_messages_per_thread(env):
    service.chat("thread-1", "u1", "你好")
    service.chat("thread-2", "u2", "谢谢你")
    s1 = service.get_session("thread-1")
    s2 = service.get_session("thread-2")
    assert len(s1["messages"]) == 2      # 用户 + 助手 各一条
    assert s1["messages"][0]["content"] == "你好"
    assert s2["messages"][0]["content"] == "谢谢你"
    assert s1["messages"][-1]["role"] == "assistant"


def test_multi_turn_ticket_then_status(env):
    first = service.chat("mt-1", "u-mt", "E1004 的电脑开不了机了")
    assert first["intent"] == "ticket"
    second = service.chat("mt-1", "u-mt", "我刚刚报的工单进度怎么样了")
    assert second["intent"] == "status"
    assert "TK-2026" in second["answer"] and "E1004" in second["answer"]


def test_graph_structure():
    from servicedesk.graph import build_graph

    graph = build_graph()
    drawing = graph.get_graph()
    node_names = set(drawing.nodes)
    for name in ("recall", "route", "ticket_agent", "status_agent", "access_agent",
                 "knowledge_agent", "chat_agent", "clarify_agent", "handoff_agent",
                 "respond"):
        assert name in node_names
    # 条件边产生的连线目标都在
    edges = {(e.source, e.target) for e in drawing.edges}
    assert ("route", "knowledge_agent") in edges
    assert ("access_agent", "handoff_agent") in edges
    assert ("knowledge_agent", "handoff_agent") in edges
