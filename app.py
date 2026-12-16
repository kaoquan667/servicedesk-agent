"""FastAPI 入口：单页前端 + 对话接口 + 会话/人工单/评测报告接口。

    python app.py
    浏览器打开 http://127.0.0.1:8400
"""
from __future__ import annotations

import json
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from servicedesk import db, service

BASE_DIR = Path(__file__).resolve().parent
STATIC_INDEX = BASE_DIR / "static" / "index.html"
REPORT_FILE = BASE_DIR / "eval" / "report.json"

app = FastAPI(title="智服台 · IT 服务台多智能体", version="1.0.0")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    session_id: str | None = None
    user_id: str = "web-user"


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_INDEX)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "servicedesk-agent"}


@app.post("/api/chat")
def chat(req: ChatRequest) -> dict:
    session_id = req.session_id or service.new_session_id()
    return service.chat(session_id, req.user_id, req.message)


@app.get("/api/session/{session_id}")
def session(session_id: str) -> dict:
    return service.get_session(session_id)


@app.get("/api/handoffs")
def handoffs() -> dict:
    return {"items": db.list_handoffs(limit=20)}


@app.get("/api/report")
def report() -> dict:
    if not REPORT_FILE.exists():
        return {"summary": None, "cases": []}
    data = json.loads(REPORT_FILE.read_text(encoding="utf-8"))
    return {"summary": data.get("summary"), "cases": [
        {"id": c["id"], "passed": c["passed"], "intent": c["intent"]} for c in data.get("cases", [])
    ]}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8400)
