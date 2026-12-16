"""SQLite 数据访问层：工单、设备、权限、转人工记录、长期记忆画像。

为什么用 SQLite：零依赖、单文件、随时可重建；适合演示与评测。
生产环境应换成 MySQL/PostgreSQL（接口不变）。
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from servicedesk import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    emp_id      TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    dept        TEXT NOT NULL,
    title       TEXT,
    email       TEXT,
    manager     TEXT
);
CREATE TABLE IF NOT EXISTS devices (
    device_id       TEXT PRIMARY KEY,
    emp_id          TEXT NOT NULL,
    model           TEXT NOT NULL,
    os              TEXT,
    purchase_date   TEXT,
    warranty_until  TEXT,
    status          TEXT DEFAULT '在用'
);
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id   TEXT PRIMARY KEY,
    emp_id      TEXT NOT NULL,
    category    TEXT NOT NULL,
    description TEXT NOT NULL,
    priority    TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT '待处理',
    assignee    TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS access_grants (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    emp_id      TEXT NOT NULL,
    system      TEXT NOT NULL,
    granted_at  TEXT NOT NULL,
    UNIQUE(emp_id, system)
);
CREATE TABLE IF NOT EXISTS access_requests (
    request_id  TEXT PRIMARY KEY,
    emp_id      TEXT NOT NULL,
    system      TEXT NOT NULL,
    reason      TEXT,
    risk_level  TEXT NOT NULL,
    status      TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS handoffs (
    handoff_id  TEXT PRIMARY KEY,
    session_id  TEXT,
    user_id     TEXT,
    emp_id      TEXT,
    reason      TEXT NOT NULL,
    summary     TEXT,
    created_at  TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT '排队中'
);
CREATE TABLE IF NOT EXISTS profiles (
    user_id     TEXT PRIMARY KEY,
    emp_id      TEXT,
    facts       TEXT DEFAULT '{}',
    updated_at  TEXT
);
"""


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(config.db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def ensure_db() -> None:
    """数据库文件不存在时自动建表并写入样本数据，保证开箱即用。"""
    path = config.db_path()
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    from servicedesk.seed import seed

    with connect() as conn:
        init_schema(conn)
        seed(conn)


def reset_db() -> None:
    """删库重建（测试 / 重置演示数据用）。"""
    path = config.db_path()
    if path.exists():
        path.unlink()
    ensure_db()


# ---------------- 查询 / 写入工具 ----------------

def _row(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row else None


def find_employee(emp_id: str) -> dict | None:
    with connect() as conn:
        return _row(conn.execute(
            "SELECT * FROM employees WHERE emp_id = ?", (emp_id,)
        ).fetchone())


def list_devices(emp_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM devices WHERE emp_id = ? ORDER BY device_id", (emp_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def _next_id(conn: sqlite3.Connection, table: str, column: str, prefix: str) -> str:
    like = f"{prefix}-%"
    n = conn.execute(
        f"SELECT COUNT(*) AS c FROM {table} WHERE {column} LIKE ?", (like,)
    ).fetchone()["c"]
    return f"{prefix}-{n + 1:03d}"


def create_ticket(emp_id: str, category: str, description: str,
                  priority: str = "P2") -> dict:
    now = _now()
    with connect() as conn:
        ticket_id = _next_id(conn, "tickets", "ticket_id", f"TK-{_today()}")
        assignee = "运维一组·陈工" if priority != "P1" else "值班经理·周工"
        conn.execute(
            "INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?)",
            (ticket_id, emp_id, category, description[:200], priority,
             "待处理", assignee, now, now),
        )
    return {"ticket_id": ticket_id, "priority": priority, "assignee": assignee,
            "status": "待处理", "created_at": now}


def get_ticket(ticket_id: str) -> dict | None:
    with connect() as conn:
        return _row(conn.execute(
            "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
        ).fetchone())


def list_open_tickets(emp_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM tickets WHERE emp_id = ? AND status NOT IN ('已关闭') "
            "ORDER BY created_at DESC", (emp_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def list_grants(emp_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM access_grants WHERE emp_id = ? ORDER BY granted_at", (emp_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def check_access(emp_id: str, system: str) -> dict | None:
    with connect() as conn:
        return _row(conn.execute(
            "SELECT * FROM access_grants WHERE emp_id = ? AND system = ?",
            (emp_id, system),
        ).fetchone())


def create_access_request(emp_id: str, system: str, reason: str,
                          risk_level: str, status: str) -> dict:
    now = _now()
    with connect() as conn:
        request_id = _next_id(conn, "access_requests", "request_id",
                              f"REQ-{_today()}")
        conn.execute(
            "INSERT INTO access_requests VALUES (?,?,?,?,?,?,?)",
            (request_id, emp_id, system, reason[:200], risk_level, status, now),
        )
    return {"request_id": request_id, "status": status}


def grant_access(emp_id: str, system: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO access_grants(emp_id, system, granted_at) "
            "VALUES (?,?,?)", (emp_id, system, _now()),
        )


def create_handoff(session_id: str, user_id: str, emp_id: str | None,
                   reason: str, summary: str) -> dict:
    now = _now()
    with connect() as conn:
        handoff_id = _next_id(conn, "handoffs", "handoff_id", f"HF-{_today()}")
        conn.execute(
            "INSERT INTO handoffs(handoff_id, session_id, user_id, emp_id, reason, "
            "summary, created_at) VALUES (?,?,?,?,?,?,?)",
            (handoff_id, session_id, user_id, emp_id, reason, summary[:500], now),
        )
    return {"handoff_id": handoff_id, "status": "排队中", "created_at": now}


def list_handoffs(limit: int = 20) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM handoffs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------- 长期记忆：用户画像 ----------------

def get_profile(user_id: str) -> dict:
    if not user_id:
        return {"user_id": "", "emp_id": None, "facts": {}}
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM profiles WHERE user_id = ?", (user_id,)
        ).fetchone()
    if not row:
        return {"user_id": user_id, "emp_id": None, "facts": {}}
    try:
        facts = json.loads(row["facts"] or "{}")
    except json.JSONDecodeError:
        facts = {}
    return {"user_id": user_id, "emp_id": row["emp_id"], "facts": facts,
            "updated_at": row["updated_at"]}


def save_profile(user_id: str, emp_id: str | None = None,
                 facts: dict[str, Any] | None = None) -> dict:
    """写入/更新画像：只覆盖传进来的字段，其余保留。"""
    if not user_id:
        return {"user_id": "", "emp_id": None, "facts": {}}
    current = get_profile(user_id)
    merged_facts = {**current.get("facts", {}), **(facts or {})}
    new_emp = emp_id if emp_id is not None else current.get("emp_id")
    with connect() as conn:
        conn.execute(
            "INSERT INTO profiles(user_id, emp_id, facts, updated_at) "
            "VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET "
            "emp_id=excluded.emp_id, facts=excluded.facts, updated_at=excluded.updated_at",
            (user_id, new_emp, json.dumps(merged_facts, ensure_ascii=False), _now()),
        )
    out = get_profile(user_id)
    return out
