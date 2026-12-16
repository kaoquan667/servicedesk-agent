# 智服台 · IT 服务台多智能体（servicedesk-agent）

一个能真正帮员工处理 IT 问题的多智能体助手：
**意图识别 → 六类专家 Agent → 工具查库 / 基础 RAG → 转人工 → 短期 + 长期记忆 → 离线评测闭环**，
用 **LangGraph** 的显式状态图编排，**不配任何 API Key 也能完整跑通并通过 20 条评测**。

> 和「一个超级 Prompt 硬答」的区别：
> 报障会真的去查员工和设备、建出带优先级和 SLA 的工单；权限申请会真的查重、区分普通/高危、
> 高危强制转审批；知识问答只基于检索到的制度文档作答并给出处；查不到就说查不到，不编。

---

## 一、它到底做了什么（真实运行输出）

问一句 `E1002 的电脑蓝屏了，整个部门都没法工作了`：

```
意图  ticket │ 路由来源 rule │ 22.9 ms
回答  已为王敏（E1002）创建报障工单 TK-20261216-001：类别「电脑」，优先级 P1，
      15 分钟内响应，预计 4 小时内解决。处理人：值班经理·周工；
      设备：ThinkPad X1 Carbon（设备编号 D-2002，保修至 2027-06-15）。
```

问一句 `E1003 申请生产数据库权限`（高危权限）：

```
路由 route → access
工具 check_access（无现有权限）→ create_access_request（REQ-20261216-001）
节点 access_agent 置 handoff_requested=True → 条件边改道 handoff_agent → create_handoff
回答  「生产数据库」属于高危权限，需直属主管与系统负责人双重审批；已提交申请单
      REQ-20261216-001，并转交 IT 安全管理员跟进（人工单号 HF-20261216-001），
      审批周期约 2 个工作日。
```

问一句 `VPN 连接超时怎么办？`（RAG）：

```
意图  knowledge │ 引用：《VPN 远程接入》·常见故障（score 6.065）；《VPN 远程接入》·连接步骤（score 5.072）
回答  根据《VPN 远程接入》· 常见故障：连接超时：先检查本地网络，再尝试切换手机热点；
      仍然失败请提交报障工单；登录提示密码错误：…
```

跨会话长期记忆：在会话 A 说 `我是 E1001`，**新开一个会话 B** 问 `帮我查一下我名下未完成的工单`：

```
意图  status
回答  E1001 名下共有 1 张未完成工单：TK-20261210-001（电脑·处理中·处理人 运维一组·陈工）。
```

---

## 二、快速开始

### 1. 建环境（只需一次）

```powershell
cd C:\Users\Administrator\WorkBuddy\2026-12-06-14-12-01\servicedesk-agent

python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

> 若提示「在此系统上禁止运行脚本」，先执行一次：
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

### 2. 命令行（不需要任何 API Key）

```powershell
python cli.py --demo                  # 跑 5 个演示场景（含跨会话记忆）
python cli.py "VPN 连接超时怎么办？"   # 单次提问
python cli.py                         # 交互模式，输入 q 退出
python cli.py --demo --trace          # 同时打印每个节点/工具的完整轨迹
python cli.py --session s1 --user u1 "E1001 申请 GitLab 权限"
```

首次运行会自动在 `data/servicedesk.db` 建库并写入 5 名员工 / 5 台设备 / 4 张工单 / 8 篇知识文档的索引。

### 3. 网页

```powershell
python app.py
```

打开 <http://127.0.0.1:8400>：
左侧对话，右侧实时展示 **意图路由 → 槽位 → 转人工 → 执行轨迹（节点 + 工具耗时）→ 知识引用 → 记忆画像/滚动摘要/澄清计数**。
点右上角「新会话」会清空对话但保留 `user_id`，用来验证长期记忆。

### 4.（可选）接真实大模型

不配也能完整运行；配置后 **意图识别与知识回答** 改由模型负责，失败自动降级回规则并记一条 `guard` 轨迹：

```powershell
copy .env.example .env
notepad .env
```

```ini
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=sk-你的key
LLM_MODEL=deepseek-chat
```

> 任何 OpenAI 兼容接口都行（DeepSeek / 通义千问 / 本地 Ollama）。
> 注意：**转人工、高危权限、P1/P2 优先级这些硬规则永远走代码**，模型只负责分类与措辞。

---

## 三、业务流程

```
                        ┌──────────────────────────────────────────────┐
用户消息 ──────────────► │ recall  读长期记忆(工号/姓名/部门) + 判断压缩   │
                        └───────────────────┬──────────────────────────┘
                                            ▼
                        ┌──────────────────────────────────────────────┐
                        │ route   意图识别 + 槽位抽取(工号/工单号/系统)  │
                        │         + 自报工号写入长期记忆                 │
                        └───────────────────┬──────────────────────────┘
              ┌───────────┬──────────┬──────┴───────┬───────────┬───────────┐
              ▼           ▼          ▼              ▼           ▼           ▼
           ticket      status     access        knowledge     chat      clarify
           报障         查工单     权限申请      知识问答       闲聊       没听懂
            │           │          │              │           │           │
            │           │     ┌────┴────┐   ┌─────┴─────┐     │           │
            │           │     │普通→自动 │   │命中→带引用 │     │      attempts+1
            │           │     │高危→审批 │   │未命中→转人工│     │      (≥2 改道)
            │           │     └────┬────┘   └─────┬─────┘     │           │
            └───────────┴──────────┼──────────────┼───────────┴───────────┘
                                   ▼              ▼
                              ┌──────────────────────────┐
                              │ handoff_agent 打包人工单  │
                              └────────────┬─────────────┘
                                           ▼
                              ┌──────────────────────────┐
                              │ respond 回答写回 messages │ → END（checkpointer 保存）
                              └──────────────────────────┘
```

7 种意图与对应专家：

| 意图 | 专家节点 | 可用工具 | 关键规则 |
|---|---|---|---|
| ticket（报障） | `ticket_agent` | find_employee / list_devices / create_ticket | 影响多人/无法工作 → P1，否则 P2；没工号先追问 |
| status（进度） | `status_agent` | get_ticket / list_open_tickets | 有工单号查单张；只有工号列未完成工单 |
| access（权限） | `access_agent` | find_employee / check_access / create_access_request / grant_access | 已有权限不重复；普通自动开通；生产数据库/财务系统/生产服务器为高危 → 提交审批 + 转人工 |
| knowledge（问答） | `knowledge_agent` | search_kb | BM25 检索 + 置信度判断；命中带引用，未命中转人工不编造 |
| chat（闲聊） | `chat_agent` | find_employee | 「我是 E1001」写入长期记忆并确认 |
| clarify（澄清） | `clarify_agent` | — | 计数 +1；连续 2 次没听懂，条件边改道 handoff |
| handoff（人工） | `handoff_agent` | create_handoff | 明确要求人工 / 高危权限 / 知识库未命中 / 两次没听懂 |

---

## 四、底层原理（白话版）

### 1. 为什么用 LangGraph 的显式图，而不是一个 if-else 或一个 Prompt

- **分流是显式的**：`StateGraph` 里每个节点一个职责，`add_conditional_edges` 把「什么情况走哪条路」画成了边。
  「面试官问这条回答怎么来的」，你能直接指到某个节点和某条边。
- **状态是共享且可持久化的**：节点往 `AgentState` 里写自己的产出（`intent`、`slots`、`answer`…），
  下一个节点只读自己需要的。挂上 `InMemorySaver` 后，同一个 `thread_id`（会话 ID）的 `messages` 自动跨轮保存，
  服务重启/换会话不会串——服务层一行 `graph.invoke(..., {"configurable": {"thread_id": session_id}})` 就够了。
- **改流程不动业务**：新增意图 = 加一个节点 + 一条映射；新增转人工条件 = 改一个返回目标。

### 2. 基础 RAG：为什么先用 BM25，不用向量库

- 知识库只有 8 篇制度文档、30 来个分块，**BM25 零依赖、离线可跑、分数可解释**；
  中文用 `jieba` 分词 + 停用词过滤，装不上 jieba 时自动退回字符二元组。
- **置信度用 coverage 而不是只看 BM25 分数**：coverage = 查询词的 idf 权重里被命中的比例（0~1），
  低于 0.22 或绝对分低于 0.8 就判「知识库没有」。这样「食堂今天午餐吃什么」不会因为撞到「今天」两个字就硬答。
- **回答是抽取式的**：从命中小节里挑与问题最相关的一句（列表项连同相邻项带出），
  **不生成新事实**，并且固定带《文档名》· 小节出处；接真实模型后由模型润色，但仍只喂检索片段、仍然附引用。
- 未命中时 `knowledge_agent` 只置 `handoff_requested=True`，由条件边改道 `handoff_agent`——
  「不知道」不是异常，是图里的一条正常路径。

### 3. 记忆系统：短期、长期、摘要各管什么

| 层次 | 存哪儿 | 存什么 | 作用 |
|---|---|---|---|
| 短期消息 | LangGraph checkpointer（`InMemorySaver`） | `messages`（用户 + 助手） | 多轮上下文（「我刚刚报的工单」） |
| 滚动摘要 | 图状态 `summary` | 较早对话的离线压缩摘要 | 超过 12 条消息时把旧消息压成摘要，再 `RemoveMessage` 删掉原文，省上下文 |
| 长期画像 | SQLite `profiles` 表（按 `user_id`） | 工号、姓名、部门、邮箱 | 跨会话记住用户（换窗口也认得） |
| 澄清计数 | 图状态 `attempts` | 连续没听懂的次数 | 达到 2 次自动转人工 |

关键点：`recall` 节点每轮先读画像并重置本轮字段；路由节点看到工号槽位就写画像。
所以「我是 E1001」在 **A 会话**说了，**B 会话**的 `recall` 就能从 SQLite 里读到 `emp_id`。

### 4. 为什么判定全走规则，模型只做分类与措辞

- 工单优先级、权限风险等级、转人工条件必须**可复现、可审计**：同一句话今天跑和明天跑结论必须一样。
- 所以这些规则写在 `rules.py` / `access_agent.py` 的常量里；模型（可选）只负责意图分类和知识回答；
  模型超时、返回非法 JSON 时自动降级成 `llm.py` 里的规则实现，并在轨迹里记 `guard` 事件。
- 离线模式不是「假模型」：它用确定性规则实现同一套接口，保证没有 API Key 的机器上也能完整验证图、记忆、评测。

### 5. 为什么并行没有用多 Agent 并发（而是串行路由）

IT 服务台场景里**意图之间互斥**：一句话只可能是报障或问制度中的一种，先路由再交给对应专家，
比「多个 Agent 同时回答再投票」更省 token、延迟更低、结果更稳定。注意别把「多智能体」等同于「必须并发」——
真正值得并发的场景（如稽核的多路核验）才用并发。

### 6. 工具白名单 + 异常不崩

- `tools.py` 里 `AGENT_TOOLS` 规定每个 Agent 能调哪些工具：知识问答 Agent 不可能误建工单（有单测断言抛 `PermissionError`）。
- 每次工具调用统一记轨迹（谁、工具名、参数摘要、耗时、成功与否），页面右侧的「执行轨迹」就是它。
- 工具异常返回 `{"error": ...}` 而不中断会话，由 Agent 决定如何回复用户。

### 7. 评测是怎么做的

`eval/cases.json` 20 条用例覆盖 7 种意图、RAG 引用、跨会话记忆、多轮、两次澄清转人工、高危权限、未命中。
每条判定是「意图 + 答案关键词 + 引用文档 + 调用工具 + 是否转人工」的合取；
指标算 **通过率 / 意图准确率 / 转人工准确率 / 检索命中率 / 平均耗时**，写入 `eval/report.json`。
当前离线基线（`python -m eval.run_eval --offline`）：

```
通过 20/20  通过率 100%   意图准确率 100%   转人工准确率 100%   检索命中率 100%
平均单轮耗时 ≈ 40 ms（首轮含 jieba 加载约 0.4s）
```

---

## 五、目录结构

```
servicedesk-agent/
├── cli.py                     # 命令行（--demo / 单次 / 交互 / --trace）
├── app.py                     # FastAPI + 单页前端（端口 8400）
├── data/
│   ├── knowledge/*.md         # 8 篇 IT 制度/操作文档（RAG 知识库）
│   └── servicedesk.db         # 首次运行自动生成（已 gitignore）
├── servicedesk/
│   ├── config.py              # 阈值、压缩参数、模型配置
│   ├── state.py               # ★ AgentState（LangGraph 状态定义）
│   ├── graph.py               # ★ 图组装：recall / route / 条件边 / respond
│   ├── service.py             # 会话服务：chat() / get_session()
│   ├── rules.py               # ★ 离线 NLU：意图规则 + 槽位抽取
│   ├── llm.py                 # 可选远程模型 + 失败降级
│   ├── tools.py               # ★ 工具注册表 + Agent 白名单 + 轨迹
│   ├── memory.py              # ★ 滚动摘要 + 长期画像读写
│   ├── db.py / seed.py        # SQLite 数据层 + 合成种子数据
│   ├── trace.py               # 请求级执行轨迹收集器（contextvar）
│   ├── rag/index.py           # ★ 分块 / BM25 / coverage / 抽取式回答
│   └── agents/
│       ├── router.py          # 意图路由
│       ├── ticket_agent.py    # 报障
│       ├── status_agent.py    # 工单进度
│       ├── access_agent.py    # 权限
│       ├── knowledge_agent.py # RAG 问答
│       ├── chat_agent.py      # 闲聊 + 澄清
│       └── handoff_agent.py   # 转人工
├── eval/
│   ├── cases.json             # 20 条评测用例
│   ├── run_eval.py            # 离线评测脚本
│   └── report.json            # 最近一次评测报告
├── tests/                     # 43 个 pytest 用例
├── static/index.html          # 对话 + 轨迹 / 引用 / 记忆可视化
├── requirements.txt
└── .env.example
```

带 ★ 的是核心，面试按这个顺序讲：`graph.py` → `router.py` → `rag/index.py` → `memory.py` → `eval/run_eval.py`。

---

## 六、测试

```powershell
python -m pytest            # 43 个用例
python -m eval.run_eval     # 20 条评测
```

测试覆盖「设计主张」而非函数覆盖率：

- 12 种问法分别路由到 7 种意图；槽位抽取（工号/工单号/系统别名最长优先）
- BM25 命中期望文档；超范围问题 confidence 不达标
- 普通权限自动开通并写库；已有权限不重复申请；高危权限不自动开通且生成人工单
- 影响多人的报障 → P1；没工号先追问、不凭空建单
- 跨会话长期记忆生效，且不同 `user_id` 之间互相隔离
- 同一会话多轮：先报障再查「我刚刚报的工单」
- 连续两次没听懂 → 自动转人工；中间成功一次就清零计数
- 消息超 12 条触发滚动摘要，原文被移除且摘要保留
- 工具白名单拦截跨 Agent 调用
- 图结构包含 recall/route 与所有专家节点、关键条件边
- 评测基线 20/20 全过

---

## 七、改造来源（如实说明）

本项目参考了 GitHub 开源仓库 **[YANG-XQ-01/customer-service-agent](https://github.com/YANG-XQ-01/customer-service-agent)**
（电商售后智能客服：FastAPI + LangGraph 路由 → 专家 Agent → 转人工、RAG、评测脚本）的**分层思路与目录约定**。
该上游仓库未附 License 文件，因此本项目**没有复制其代码**，所有代码与内容均为重写，区别如下：

| 维度 | 上游模板 | 本项目 |
|---|---|---|
| 领域 | 电商售后（订单/售后/知识） | 企业 IT 服务台（报障/工单/权限/制度） |
| 存储 | MySQL + Milvus + Redis + Docker Compose | 纯 SQLite 单文件，零外部服务 |
| 检索 | 向量库 Milvus + 远程 embedding | BM25 + coverage 置信度 + 抽取式回答，离线可跑 |
| 模型依赖 | 必须通义千问 API | 默认可离线（规则实现），可选接任意 OpenAI 兼容模型，失败降级 |
| 记忆 | Redis 存会话历史与计数 | LangGraph checkpointer + 滚动摘要 + SQLite 长期画像 |
| 图结构 | 路由 + 4 个业务节点 + 转人工 | 路由 + 6 类专家 + recall/respond + 多条条件边（高危/未命中/两次澄清） |
| 评测/测试 | 上游自带评测脚本 | 全新 20 条用例与 43 个 pytest 用例，报告落盘 |

---

## 八、已知限制

- 5 名员工、5 台设备、4 张工单、8 篇制度文档全部是**合成数据**，不对应真实公司或真实人员。
- 会话短期状态存在进程内存（`InMemorySaver`），重启或多 worker 不共享；生产需换 Redis/Postgres checkpointer。
- 知识库只有 30 来个分块，BM25 足够；文档规模上千后应换成向量检索或混合检索（只替换 `rag/index.py` 的 `search_kb`）。
- 离线规则覆盖常见问法；更口语化、更复杂的表达建议配置真实模型（远程模式已内置降级）。
- 未接入真实 SSO / 工单系统 / 审批流；`create_ticket`、`create_handoff` 等工具换成真实 API 即可，图不变。
