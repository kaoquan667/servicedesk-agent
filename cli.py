"""命令行入口：跑演示场景 / 单次提问 / 交互式对话。

用法（在项目根目录）：
    python cli.py --demo
    python cli.py "VPN 连接超时怎么办？"
    python cli.py --session s1 --user u1 "E1001 申请 GitLab 权限"
    python cli.py            # 进入交互模式，输入 q 退出
    python cli.py --demo --trace   # 同时打印完整执行轨迹
"""
from __future__ import annotations

import argparse
import sys

from servicedesk import service

INTENT_CN = {
    "ticket": "报障", "status": "工单进度", "access": "权限申请",
    "knowledge": "知识问答", "chat": "闲聊", "clarify": "澄清", "handoff": "转人工",
}


def _print_result(r: dict, show_trace: bool = False) -> None:
    intent = f"{r['intent']}（{INTENT_CN.get(r['intent'], '')}）"
    print(f"  意图     : {intent}  [路由来源: {r['route_source']}]")
    print(f"  回答     : {r['answer']}")
    if r["citations"]:
        cites = "；".join(f"《{c['doc']}》·{c['section']}({c['score']})" for c in r["citations"])
        print(f"  引用     : {cites}")
    if r["handoff"]:
        print(f"  转人工   : 是  人工单号 {r['handoff_id']}")
    if r["profile"].get("emp_id"):
        print(f"  长期记忆 : 工号 {r['profile']['emp_id']}"
              + (f" / {r['profile']['facts'].get('name', '')}（{r['profile']['facts'].get('dept', '')}）"
                 if r['profile'].get('facts') else ""))
    if r["summary"]:
        print(f"  滚动摘要 : {r['summary'][-70:]}")
    print(f"  耗时     : {r['latency_ms']} ms")
    if show_trace:
        print("  轨迹     :")
        for e in r["trace"]:
            detail = {k: v for k, v in e.items() if k not in ("kind", "name", "at_ms")}
            print(f"    @{e.get('at_ms', 0):>6}ms  {e['kind']:<6} {e.get('name', ''):<14} {detail or ''}")


def run_demo(show_trace: bool) -> None:
    scenarios = [
        ("知识问答（基础 RAG + 引用）", "demo-kb", "demo-user-kb", "VPN 连接超时怎么办？"),
        ("设备报障（P1 紧急工单）", "demo-ticket", "demo-user-tk",
         "E1002 的电脑蓝屏了，整个部门都没法工作了"),
        ("高危权限（规则强制转人工审批）", "demo-access", "demo-user-ac",
         "E1003 申请生产数据库权限"),
        ("未知问题（知识库未命中不编造）", "demo-miss", "demo-user-miss", "食堂今天午餐吃什么"),
    ]
    for i, (title, session, user, q) in enumerate(scenarios, 1):
        print(f"\n【场景 {i}】{title}")
        print(f"用户 > {q}")
        r = service.chat(session, user, q)
        _print_result(r, show_trace)

    print("\n【场景 5】长期记忆：A 会话自报工号 → B 会话新开窗口直接查工单")
    print("用户 > 我是 E1001")
    _print_result(service.chat("demo-mem-a", "demo-mem-user", "我是 E1001"), show_trace)
    print("用户 > 帮我查一下我名下未完成的工单   （新会话，仅 user_id 相同）")
    _print_result(service.chat("demo-mem-b", "demo-mem-user", "帮我查一下我名下未完成的工单"), show_trace)


def run_repl(session: str, user: str, show_trace: bool) -> None:
    print("IT 服务台智能助手（输入 q 退出）")
    while True:
        try:
            message = input("\n用户 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if message.lower() in ("q", "quit", "exit"):
            break
        if not message:
            continue
        r = service.chat(session, user, message)
        _print_result(r, show_trace)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="IT 服务台多智能体 CLI")
    parser.add_argument("message", nargs="?", help="单次提问内容")
    parser.add_argument("--demo", action="store_true", help="运行内置演示场景")
    parser.add_argument("--session", default="cli-session", help="会话 ID")
    parser.add_argument("--user", default="cli-user", help="用户 ID（长期记忆按它隔离）")
    parser.add_argument("--trace", action="store_true", help="打印完整执行轨迹")
    args = parser.parse_args()

    if args.demo:
        run_demo(args.trace)
    elif args.message:
        r = service.chat(args.session, args.user, args.message)
        _print_result(r, args.trace)
    else:
        run_repl(args.session, args.user, args.trace)


if __name__ == "__main__":
    main()
