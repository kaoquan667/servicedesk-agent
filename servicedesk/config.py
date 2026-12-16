"""集中配置：路径、模型接入、记忆与检索参数。

所有可调项都收在这里，节点代码不写死常量。
"""
from __future__ import annotations

import os
from pathlib import Path

try:  # .env 可选；没装 python-dotenv 也能跑
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:  # pragma: no cover
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"

# ---------- 数据 ----------
def db_path() -> Path:
    """SQLite 路径。测试用环境变量 SD_DB_PATH 指到临时文件，互不干扰。"""
    return Path(os.environ.get("SD_DB_PATH") or (DATA_DIR / "servicedesk.db"))


# ---------- 记忆 ----------
# 消息数超过 COMPRESS_AFTER 时触发压缩：更早的消息压成摘要，只留最近 KEEP 条原文
COMPRESS_AFTER = 12
KEEP_MESSAGES = 6

# ---------- 检索 ----------
RAG_TOP_K = 3
RAG_MIN_COVERAGE = 0.22   # 查询词权重被命中的比例，低于它就认为「知识库没有」
RAG_MIN_SCORE = 0.8       # BM25 绝对分下限，防止只靠常见词蒙中

# ---------- 转人工 ----------
CLARIFY_LIMIT = 2         # 连续两次没听懂就转人工

# ---------- 模型（可选） ----------
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "").rstrip("/")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "deepseek-chat")
LLM_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "20"))
LLM_ENABLED = os.environ.get("SD_LLM", "auto")  # auto=有 key 就用；off=强制离线


def remote_llm_configured() -> bool:
    if LLM_ENABLED.lower() in ("off", "0", "false", "no"):
        return False
    return bool(LLM_API_KEY and LLM_BASE_URL)
