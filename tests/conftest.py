"""pytest 公共夹具：每个用例一份独立的临时数据库 + 清空的内存图。"""
from __future__ import annotations

import pytest

from servicedesk import db, service


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("SD_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("SD_LLM", "off")
    service.reset_runtime()
    db.ensure_db()
    yield tmp_path
    service.reset_runtime()
