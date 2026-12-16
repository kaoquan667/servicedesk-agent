# 架构说明

## 1. 一次请求经过哪些节点

```
POST /api/chat {message, session_id, user_id}
  └─ service.chat()
       ├─ trace.begin()                    清空本轮轨迹收集器
       ├─ graph.invoke(state, thread_id=session_id)
       │    recall  → 读 profiles 表；必要时压缩旧消息（RemoveMessage）
       │    route   → llm.route()：规则 or 远程模型；自报工号写 profiles
       │    expert  → 调工具（白名单）/ 检索 / 生成回答
       │    [handoff] → 写 handoffs 表，打包最近对话
       │    respond → 把回答作为 AIMessage 写回 messages
       └─ 返回 answer / intent / citations / trace / profile / messages
```

## 2. 状态字段说明

| 字段 | 是否跨轮保留 | 说明 |
|---|---|---|
| messages | 是（checkpointer） | 用户/助手消息列表，add_messages 归并 |
| summary | 是 | 早期对话摘要，压缩时更新 |
| attempts | 是 | 连续没听懂次数，成功回答或转人工后清零 |
| profile | 否（每轮从 SQLite 重读） | 长期画像：emp_id / facts |
| intent / slots / route_source | 否 | 本轮路由结果 |
| answer / citations / handoff_* | 否 | 本轮产出 |

## 3. 扩展方式

- **新增意图**：`rules.py` 加关键词/规则 → `state.py` 不变 → 新增 `agents/xxx_agent.py` →
  `graph.py` 的 `ROUTE_TARGETS` 加映射并 `add_node`。
- **新增知识**：往 `data/knowledge/` 放 `.md`（用 `##` 分小节），重启进程即可自动重建索引。
- **新增工具**：`tools.py` 注册函数，并把工具名加进对应 Agent 的 `AGENT_TOOLS` 白名单。
- **换真实模型**：在 `.env` 填 `LLM_BASE_URL / LLM_API_KEY / LLM_MODEL`；失败自动降级为规则。
- **换持久化**：`service.py` 把 `InMemorySaver` 换成 Redis/Postgres checkpointer；`db.py` 把 SQLite 换成真实数据库。
