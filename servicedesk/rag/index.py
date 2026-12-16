"""基础 RAG：Markdown 分块 → 中文二元组 BM25 检索 → 抽取式作答。

设计取舍（面试常问）：
- 不引入向量库：知识库只有几十个分块，BM25 零依赖、可解释、离线可测；
  上规模后再换向量检索或混合检索（接口不变，只换 retriever）。
- 中文不做分词依赖：按连续汉字切二元组（bigram），"VPN 权限" → vpn / 权限，
  "连接超时" → 连接 / 接超 / 超时；配一份停用词表过滤「怎么/什么」这类噪声。
- 置信度用 coverage（查询词 idf 权重被命中的比例），而不是只看 BM25 分数：
  BM25 分数随文档长度变化，不好定阈值；coverage 0~1 更稳定，低于阈值就判「没查到」。
"""
from __future__ import annotations

import logging
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from servicedesk import config

try:  # 有 jieba 用分词；没装则退回字符二元组，保证零依赖也能跑
    import jieba

    jieba.setLogLevel(logging.WARNING)
    _HAS_JIEBA = True
except Exception:  # pragma: no cover
    _HAS_JIEBA = False

# 过滤高频虚词/疑问词，避免「怎么/什么/的」拉低置信度
STOP_WORDS = {
    "的", "了", "吗", "呢", "啊", "呀", "吧", "哦", "是", "在", "有", "和", "与", "及",
    "或", "还", "就", "都", "也", "把", "被", "给", "为", "对", "从", "到", "这", "那",
    "个", "我", "你", "他", "她", "它", "我们", "你们", "请问", "一下", "怎么", "什么",
    "如何", "可以", "是否", "多少", "多久", "哪些", "哪个", "哪里", "应该", "需要", "帮",
    "帮我", "想", "要", "能", "不能", "能否", "有没有", "是不是", "以及", "还是", "就是",
    "如果", "的话", "麻烦", "告诉", "关于", "对于", "今天", "现在", "一下", "办", "弄",
    "请", "问", "用", "做", "去", "来", "上", "下", "中", "里", "后", "前",
}

_ASCII_RE = re.compile(r"[a-z0-9][a-z0-9_.%+-]*")
_CN_RE = re.compile(r"[\u4e00-\u9fff]+")


def _bigram_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for run in _CN_RE.findall(text.lower()):
        if len(run) == 1:
            tokens.append(run)
            continue
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in STOP_WORDS:
                tokens.append(bg)
    return tokens


def tokenize(text: str) -> list[str]:
    """英文/数字按词，中文优先 jieba 分词，失败则退回二元组。"""
    low = text.lower()
    if not _HAS_JIEBA:
        return _ASCII_RE.findall(low) + _bigram_tokens(low)
    tokens: list[str] = []
    for word in jieba.lcut(low):
        word = word.strip()
        if not word or word in STOP_WORDS:
            continue
        if _ASCII_RE.fullmatch(word):
            tokens.append(word)
        elif _CN_RE.fullmatch(word):
            tokens.append(word)
    return tokens


@dataclass
class Chunk:
    chunk_id: str
    doc: str
    section: str
    body: str
    text: str = field(default="")

    def __post_init__(self) -> None:
        if not self.text:
            self.text = f"{self.doc} {self.section}\n{self.body}"


def load_chunks(knowledge_dir: Path | None = None) -> list[Chunk]:
    """按 `## 小节` 切分所有 Markdown 文档，一个小节一个分块。"""
    root = knowledge_dir or config.KNOWLEDGE_DIR
    chunks: list[Chunk] = []
    for path in sorted(root.glob("*.md")):
        lines = path.read_text(encoding="utf-8").splitlines()
        doc_title = path.stem
        section, buf = None, []

        def flush() -> None:
            if section is None:
                return
            body = "\n".join(buf).strip()
            if body:
                chunks.append(Chunk(
                    chunk_id=f"{doc_title}::{section}",
                    doc=doc_title,
                    section=section,
                    body=body,
                ))

        for line in lines:
            if line.startswith("# "):
                doc_title = line[2:].strip() or doc_title
                continue
            if line.startswith("## "):
                flush()
                section, buf = line[3:].strip(), []
                continue
            if section is not None:
                buf.append(line)
        flush()
    return chunks


class BM25Index:
    """Okapi BM25（k1=1.5, b=0.75），带 coverage 置信度。"""

    k1 = 1.5
    b = 0.75

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.tfs = [Counter(tokenize(c.text)) for c in chunks]
        self.lengths = [sum(tf.values()) for tf in self.tfs]
        self.avg_len = (sum(self.lengths) / len(self.lengths)) if self.lengths else 1.0
        self.n = len(chunks)
        df: Counter = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        self.idf = {
            t: math.log(1 + (self.n - n + 0.5) / (n + 0.5))
            for t, n in df.items()
        }
        self._unseen_idf = math.log(1 + (self.n - 0.5) / 0.5) if self.n else 1.0

    def _idf(self, token: str) -> float:
        return self.idf.get(token, self._unseen_idf)

    def search(self, query: str, k: int = config.RAG_TOP_K) -> list[dict]:
        q_tokens = tokenize(query)
        if not q_tokens or not self.chunks:
            return []
        q_unique = set(q_tokens)
        total_weight = sum(self._idf(t) for t in q_unique) or 1.0
        scored: list[dict] = []
        for i, chunk in enumerate(self.chunks):
            tf = self.tfs[i]
            dl = self.lengths[i]
            score = 0.0
            matched_weight = 0.0
            for t in q_unique:
                f = tf.get(t, 0)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * dl / (self.avg_len or 1))
                score += self._idf(t) * (f * (self.k1 + 1)) / denom
                matched_weight += self._idf(t)
            if score <= 0:
                continue
            scored.append({
                "chunk": chunk,
                "score": round(score, 3),
                "coverage": round(matched_weight / total_weight, 3),
            })
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:k]


@lru_cache(maxsize=4)
def _index_for(path_str: str) -> BM25Index:
    return BM25Index(load_chunks(Path(path_str)))


def get_index(knowledge_dir: Path | None = None) -> BM25Index:
    root = knowledge_dir or config.KNOWLEDGE_DIR
    return _index_for(str(root.resolve()))


def search_kb(query: str, k: int = config.RAG_TOP_K) -> list[dict]:
    """返回按分数排序的命中列表，每项含 chunk / score / coverage。"""
    return get_index().search(query, k=k)


def is_confident(query: str, hits: list[dict]) -> bool:
    """是否算「查到了」：既要命中足够多的查询词，也要有绝对分数支撑。"""
    if not hits:
        return False
    top = hits[0]
    return (top["coverage"] >= config.RAG_MIN_COVERAGE
            and top["score"] >= config.RAG_MIN_SCORE)


def _line_score(line: str, q_weighted: dict[str, float]) -> float:
    toks = set(tokenize(line))
    return sum(w for t, w in q_weighted.items() if t in toks)


def extractive_answer(question: str, hit: dict, max_lines: int = 3) -> str:
    """离线抽取式回答：从命中的小节里挑与问题最相关的原句，不生成新事实。"""
    chunk: Chunk = hit["chunk"]
    lines = [ln.strip() for ln in chunk.body.splitlines() if ln.strip()]
    if not lines:
        return f"根据《{chunk.doc}》· {chunk.section}：{chunk.body[:120]}"
    toks = set(tokenize(question))
    q_weighted = {t: get_index()._idf(t) for t in toks}
    best_i = max(range(len(lines)), key=lambda i: _line_score(lines[i], q_weighted))

    def is_list_item(s: str) -> bool:
        return s.startswith(("- ", "* ")) or bool(re.match(r"^\d+[.、)]\s*", s))

    picked = [lines[best_i]]
    if is_list_item(lines[best_i]):
        # 列表项连同相邻的同级列表项一起带出，语义更完整（最多 max_lines 行）
        j = best_i + 1
        while j < len(lines) and len(picked) < max_lines and is_list_item(lines[j]):
            picked.append(lines[j])
            j += 1
    text = "；".join(
        re.sub(r"^(-\s*|\d+[.、)]\s*)", "", s).rstrip("。；;") for s in picked
    )
    return f"根据《{chunk.doc}》· {chunk.section}：{text}。"
