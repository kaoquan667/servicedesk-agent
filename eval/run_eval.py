"""离线回归评测：20 条用例，覆盖 7 种意图、RAG 引用、记忆、转人工与槽位追问。

用法（在项目根目录）：
    python -m eval.run_eval              # 跑全部
    python -m eval.run_eval --case kb-sla
    python -m eval.run_eval --offline    # 强制不使用远程模型（结果可复现）
    python -m eval.run_eval --limit 5

评测指标：
- pass_rate      用例通过率（意图 + 答案关键词 + 引用 + 工具 + 转人工 全部符合）
- intent_accuracy    意图识别准确率
- handoff_accuracy   转人工判定准确率（期望值与实际值一致）
- retrieval_hit_rate 带引用要求的用例中，期望文档出现在 citations 的比例
- avg_latency_ms     平均单轮耗时
结果写入 eval/report.json。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CASES_FILE = BASE_DIR / "eval" / "cases.json"
REPORT_FILE = BASE_DIR / "eval" / "report.json"

# 必须在导入 servicedesk 之前指向临时库，保证每次评测从同一份种子数据开始
_EVAL_DB = Path(tempfile.gettempdir()) / "servicedesk_eval.db"
if _EVAL_DB.exists():
    _EVAL_DB.unlink()
os.environ["SD_DB_PATH"] = str(_EVAL_DB)

from servicedesk import service  # noqa: E402


def _load_cases() -> list[dict]:
    return json.loads(CASES_FILE.read_text(encoding="utf-8"))


def _check(result: dict, expect: dict) -> list[str]:
    failures: list[str] = []
    if "intent" in expect and result["intent"] != expect["intent"]:
        failures.append(f"意图: 期望 {expect['intent']} 实际 {result['intent']}")
    if "handoff" in expect and result["handoff"] != expect["handoff"]:
        failures.append(f"转人工: 期望 {expect['handoff']} 实际 {result['handoff']}")
    answer = result["answer"].lower()
    for kw in expect.get("contains", []):
        if kw.lower() not in answer:
            failures.append(f"答案缺少「{kw}」")
    if "doc" in expect:
        docs = [c["doc"] for c in result.get("citations", [])]
        if expect["doc"] not in docs:
            failures.append(f"引用缺少文档《{expect['doc']}》 实际 {docs}")
    if "tool" in expect:
        tools = [e.get("name") for e in result.get("trace", []) if e.get("kind") == "tool"]
        if expect["tool"] not in tools:
            failures.append(f"未调用工具 {expect['tool']} 实际 {tools}")
    return failures


def run(case: dict) -> dict:
    service.reset_runtime()
    session_ids = {
        key: f"eval-{case['id']}-{key}"
        for key in {t.get("session", "a") for t in case["turns"]}
    }
    result: dict = {}
    for turn in case["turns"]:
        result = service.chat(
            session_ids[turn.get("session", "a")],
            f"eval-{case['id']}",
            turn["message"],
        )
    failures = _check(result, case["expect"])
    return {
        "id": case["id"],
        "desc": case.get("desc", ""),
        "passed": not failures,
        "intent": result["intent"],
        "handoff": result["handoff"],
        "latency_ms": result["latency_ms"],
        "answer": result["answer"],
        "citations": [c["doc"] for c in result.get("citations", [])],
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="IT 服务台多智能体 离线评测")
    parser.add_argument("--case", help="只跑指定 id")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条")
    parser.add_argument("--offline", action="store_true", help="强制离线模式（不调远程模型）")
    args = parser.parse_args()

    if args.offline:
        os.environ["SD_LLM"] = "off"

    cases = _load_cases()
    if args.case:
        cases = [c for c in cases if c["id"] == args.case]
        if not cases:
            print(f"没有找到用例：{args.case}")
            return 2
    if args.limit:
        cases = cases[: args.limit]

    rows = [run(c) for c in cases]

    total = len(rows)
    passed = sum(r["passed"] for r in rows)
    intent_cases = handled = handoff_total = handoff_ok = 0
    doc_cases = doc_hit = 0
    for case, row in zip(cases, rows):
        expect = case["expect"]
        if "intent" in expect:
            intent_cases += 1
            handled += row["intent"] == expect["intent"]
        if "handoff" in expect:
            handoff_total += 1
            handoff_ok += row["handoff"] == expect["handoff"]
        if "doc" in expect:
            doc_cases += 1
            doc_hit += expect["doc"] in row["citations"]

    def ratio(a: int, b: int) -> float:
        return round(a / b, 4) if b else 1.0

    summary = {
        "total": total,
        "passed": passed,
        "pass_rate": ratio(passed, total),
        "intent_accuracy": ratio(handled, intent_cases),
        "handoff_accuracy": ratio(handoff_ok, handoff_total),
        "retrieval_hit_rate": ratio(doc_hit, doc_cases),
        "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / total, 1) if total else 0,
    }

    print(f"{'用例':<32}{'结果':<6}{'意图':<10}{'转人工':<8}耗时")
    for row in rows:
        print(f"{row['id']:<32}{'通过' if row['passed'] else '失败':<6}{row['intent']:<10}"
              f"{'是' if row['handoff'] else '否':<8}{row['latency_ms']} ms")
        for f in row["failures"]:
            print(f"    ✗ {f}")
    print("\n== 汇总 ==")
    print(f"通过 {summary['passed']}/{summary['total']}  通过率 {summary['pass_rate']:.0%}")
    print(f"意图准确率 {summary['intent_accuracy']:.0%}  转人工准确率 {summary['handoff_accuracy']:.0%}  "
          f"检索命中率 {summary['retrieval_hit_rate']:.0%}  平均耗时 {summary['avg_latency_ms']} ms")

    REPORT_FILE.write_text(
        json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"报告已写入 {REPORT_FILE}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
