from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
DB_PATH = DATA / "harness.db"
ARTIFACT_DIR = DATA / "artifacts"
ARTIFACT_DIR.mkdir(exist_ok=True)

app = FastAPI(title="智协 Agent Harness", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

LOCK = threading.Lock()
TENANTS = {
    "tenant-acme": {"id": "tenant-acme", "name": "星云制造 · 研发中心", "plan": "Enterprise", "quota": 18},
    "tenant-lab": {"id": "tenant-lab", "name": "智协实验室", "plan": "Team", "quota": 8},
}
USERS = {
    "user-qiu": {"id": "user-qiu", "name": "丘炀", "role": "owner", "tenant_id": "tenant-acme"},
    "user-demo": {"id": "user-demo", "name": "演示成员", "role": "member", "tenant_id": "tenant-lab"},
}
SKILLS = [
    {"id": "skill-report", "name": "项目报告生成", "version": "1.2.0", "summary": "将对话、资料和任务步骤整理成结构化 Markdown 报告。", "installed": True},
    {"id": "skill-data", "name": "数据整理助手", "version": "0.9.1", "summary": "读取 CSV 或表格型文本，输出字段说明和异常概览。", "installed": True},
    {"id": "skill-review", "name": "代码评审清单", "version": "0.6.0", "summary": "按工程规范检查实现、风险和可维护性。", "installed": False},
]
KNOWLEDGE = [
    {"id": "kb-engineering", "name": "企业工程规范库", "docs": 124, "status": "synced", "description": "研发流程、接口规范、上线与安全要求"},
    {"id": "kb-project", "name": "通用 Agent 项目资料库", "docs": 38, "status": "synced", "description": "开题、模块说明、冲刺与验收材料"},
]
SOURCES = [
    {"title": "多租户边界设计说明", "snippet": "Conversation、Task、Artifact、Memory 均绑定 workspace_id 与 user_id。", "score": 0.96},
    {"title": "Agent 运行状态机", "snippet": "queued → capacity_wait → sandbox_create → input_materialize → skill_inject → agent_running → artifact_publish → completed。", "score": 0.92},
    {"title": "普通对话与 Agent 分工", "snippet": "普通 Chat 不创建 Sandbox，复杂任务才进入 Scheduler 和隔离执行环境。", "score": 0.88},
]


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS conversations (
          id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL,
          title TEXT NOT NULL, mode TEXT NOT NULL, model TEXT NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
          id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, tenant_id TEXT NOT NULL,
          user_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL,
          meta TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
          id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL,
          title TEXT NOT NULL, prompt TEXT NOT NULL, status TEXT NOT NULL,
          stage TEXT NOT NULL, fencing_token INTEGER NOT NULL, lease_owner TEXT,
          artifact_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS artifacts (
          id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL,
          name TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL,
          path TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit (
          id TEXT PRIMARY KEY, tenant_id TEXT, user_id TEXT, action TEXT NOT NULL,
          resource TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL
        );
        """
    )
    return conn


def current_user(x_demo_user: str | None, x_demo_tenant: str | None) -> dict[str, Any]:
    user = USERS.get(x_demo_user or "user-qiu", USERS["user-qiu"]).copy()
    if x_demo_tenant in TENANTS and user["role"] == "owner":
        user["tenant_id"] = x_demo_tenant
    user["tenant"] = TENANTS[user["tenant_id"]]
    return user


def audit(user: dict[str, Any], action: str, resource: str, detail: dict[str, Any] | None = None) -> None:
    with LOCK, db() as conn:
        conn.execute(
            "INSERT INTO audit VALUES (?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), user["tenant_id"], user["id"], action, resource, json.dumps(detail or {}, ensure_ascii=False), utcnow()),
        )


def owned(row: sqlite3.Row | None, user: dict[str, Any]) -> sqlite3.Row:
    if not row or row["tenant_id"] != user["tenant_id"] or row["user_id"] != user["id"]:
        raise HTTPException(404, "资源不存在")
    return row


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=8000)
    mode: str = Field(default="chat", pattern="^(chat|agent)$")
    model: str = "Enterprise LLM · Standard"
    knowledge_id: str | None = "kb-engineering"
    skill_id: str | None = None
    file_names: list[str] = []
    idempotency_key: str | None = None


class TaskRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    title: str = "企业资料任务"
    skill_id: str | None = "skill-report"
    file_names: list[str] = []


class RAGRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    knowledge_id: str = "kb-engineering"


def context_for(user: dict[str, Any], conversation_id: str, request: ChatRequest) -> dict[str, Any]:
    conn = db()
    recent = conn.execute("SELECT role,content FROM messages WHERE conversation_id=? ORDER BY created_at DESC LIMIT 6", (conversation_id,)).fetchall()
    recent = list(reversed([dict(x) for x in recent]))
    memory = ["用户偏好工程化、可解释的方案", "当前项目关注云端多租户通用 Agent Harness"]
    hits = SOURCES[:2] if request.knowledge_id else []
    return {
        "system": "你是智协 Agent 的企业助手，遵循租户策略、最小权限和工具边界。",
        "tenant": {"id": user["tenant_id"], "name": user["tenant"]["name"]},
        "checkpoint": "本会话正在讨论企业知识与任务协同平台",
        "memory": memory,
        "recent": recent,
        "retrieval": hits,
        "files": request.file_names,
        "budget": {"recent_messages": 6, "rag_hits": len(hits), "memory_facts": len(memory)},
    }


def demo_answer(request: ChatRequest, ctx: dict[str, Any]) -> str:
    q = request.message.strip()
    if "隔离" in q or "多租户" in q:
        return "在演示平台中，所有会话、任务、文件和记忆都绑定 tenant_id 与 user_id。BFF 在资源查询时执行 Owner 校验，跨租户请求统一返回资源不存在。复杂任务再由 Scheduler 分配带 Lease 和 fencing token 的执行权。"
    if "总结" in q or "项目" in q:
        return "这个项目把 Canvas 工作台、BFF、Chat Worker、Agent Scheduler、Skill/RAG 能力和 Sandbox Controller 组织成 Harness。普通 Chat 走轻量链路，复杂任务持久入队并按阶段推进，最终产物回到 Artifact 登记。"
    return f"我已在 {ctx['tenant']['name']} 的受控上下文中处理这条消息。当前采用 {request.model}，保留了 {len(ctx['recent'])} 条近期对话、{len(ctx['memory'])} 条长期记忆，并{('使用了知识库来源。' if ctx['retrieval'] else '未启用知识库。')}"


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "harness-agent-platform", "mode": "demo", "time": utcnow()}


@app.get("/api/me")
def me(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    return current_user(x_demo_user, x_demo_tenant)


@app.get("/api/tenants")
def tenants() -> list[dict[str, Any]]:
    return list(TENANTS.values())


@app.get("/api/conversations")
def conversations(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = current_user(x_demo_user, x_demo_tenant)
    with db() as conn:
        rows = conn.execute("SELECT * FROM conversations WHERE tenant_id=? AND user_id=? ORDER BY updated_at DESC", (user["tenant_id"], user["id"])).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/chat")
def chat(req: ChatRequest, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    with LOCK, db() as conn:
        conversation_id = req.conversation_id
        if conversation_id:
            row = conn.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
            owned(row, user)
        else:
            conversation_id = str(uuid.uuid4())
            now = utcnow()
            conn.execute("INSERT INTO conversations VALUES (?,?,?,?,?,?,?,?)", (conversation_id, user["tenant_id"], user["id"], req.message[:24], req.mode, req.model, now, now))
        ctx = context_for(user, conversation_id, req)
        now = utcnow()
        conn.execute("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), conversation_id, user["tenant_id"], user["id"], "user", req.message, json.dumps({"mode": req.mode}, ensure_ascii=False), now))
        answer = demo_answer(req, ctx)
        meta = {"sources": ctx["retrieval"], "context": ctx, "mode": req.mode, "demo": True}
        conn.execute("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), conversation_id, user["tenant_id"], user["id"], "assistant", answer, json.dumps(meta, ensure_ascii=False), utcnow()))
        conn.execute("UPDATE conversations SET updated_at=? WHERE id=?", (utcnow(), conversation_id))
    audit(user, "chat.completed", f"conversation:{conversation_id}", {"mode": req.mode, "knowledge_id": req.knowledge_id})
    return {"conversation_id": conversation_id, "message": answer, "sources": ctx["retrieval"], "context": ctx, "status": "completed", "mode": req.mode}


@app.get("/api/conversations/{conversation_id}/messages")
def messages(conversation_id: str, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = current_user(x_demo_user, x_demo_tenant)
    with db() as conn:
        owned(conn.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone(), user)
        rows = conn.execute("SELECT * FROM messages WHERE conversation_id=? ORDER BY created_at", (conversation_id,)).fetchall()
    return [{**dict(r), "meta": json.loads(r["meta"])} for r in rows]


@app.get("/api/skills")
def skills() -> list[dict[str, Any]]:
    return SKILLS


@app.post("/api/skills/{skill_id}/toggle")
def toggle_skill(skill_id: str, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    skill = next((x for x in SKILLS if x["id"] == skill_id), None)
    if not skill:
        raise HTTPException(404, "Skill 不存在")
    skill["installed"] = not skill["installed"]
    audit(user, "skill.toggled", f"skill:{skill_id}", {"installed": skill["installed"]})
    return skill


@app.get("/api/rag/configs")
def rag_configs(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = current_user(x_demo_user, x_demo_tenant)
    return [{**k, "owner": user["tenant_id"], "credential": "protected"} for k in KNOWLEDGE]


@app.post("/api/rag/search")
def rag_search(req: RAGRequest, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    terms = set(re.findall(r"[\w\u4e00-\u9fff]+", req.query.lower()))
    hits = []
    for item in SOURCES:
        score = item["score"] if terms else 0.0
        if any(t in (item["title"] + item["snippet"]).lower() for t in terms):
            hits.append({**item, "tenant_id": user["tenant_id"]})
    audit(user, "rag.search", f"knowledge:{req.knowledge_id}", {"query": req.query, "hits": len(hits)})
    return {"query": req.query, "knowledge_id": req.knowledge_id, "hits": hits[:3], "limited": True}


STAGES = ["queued", "capacity_wait", "sandbox_create", "input_materialize", "skill_inject", "agent_running", "artifact_publish", "completed"]


@app.post("/api/tasks")
def create_task(req: TaskRequest, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    task_id = str(uuid.uuid4())
    now = utcnow()
    with LOCK, db() as conn:
        conn.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (task_id, user["tenant_id"], user["id"], req.title, req.prompt, "running", "queued", 1, None, None, now, now))
    audit(user, "agent.created", f"task:{task_id}", {"skill_id": req.skill_id, "files": req.file_names})
    return advance_task(task_id, user, req)


def advance_task(task_id: str, user: dict[str, Any], req: TaskRequest | None = None) -> dict[str, Any]:
    with LOCK, db() as conn:
        row = owned(conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone(), user)
        stage_idx = min(STAGES.index(row["stage"]) + 1, len(STAGES) - 1)
        stage = STAGES[stage_idx]
        artifact_id = row["artifact_id"]
        if stage == "artifact_publish":
            artifact_id = str(uuid.uuid4())
            content = f"# Harness Agent 任务结果\n\n- 租户：{user['tenant']['name']}\n- 任务：{row['title']}\n- 执行模式：隔离 Agent 演示\n- Lease：fencing-{row['fencing_token']}\n\n## 任务摘要\n\n{row['prompt']}\n\n任务已按队列、沙箱、Skill 注入、运行和产物发布阶段完成。"
            path = ARTIFACT_DIR / f"{artifact_id}.md"
            path.write_text(content, encoding="utf-8")
            conn.execute("INSERT INTO artifacts VALUES (?,?,?,?,?,?,?,?)", (artifact_id, user["tenant_id"], user["id"], "agent-result.md", "text/markdown", len(content.encode()), str(path), utcnow()))
        status = "completed" if stage == "completed" else "running"
        conn.execute("UPDATE tasks SET stage=?,status=?,artifact_id=?,lease_owner=?,updated_at=? WHERE id=?", (stage, status, artifact_id, "demo-scheduler", utcnow(), task_id))
        result = {**dict(conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())}
    return result


@app.get("/api/tasks")
def tasks(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = current_user(x_demo_user, x_demo_tenant)
    with db() as conn:
        rows = conn.execute("SELECT * FROM tasks WHERE tenant_id=? AND user_id=? ORDER BY updated_at DESC", (user["tenant_id"], user["id"])).fetchall()
    return [dict(x) for x in rows]


@app.post("/api/tasks/{task_id}/advance")
def advance(task_id: str, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    result = advance_task(task_id, user)
    audit(user, "agent.stage", f"task:{task_id}", {"stage": result["stage"], "fencing_token": result["fencing_token"]})
    return result


@app.post("/api/tasks/{task_id}/cancel")
def cancel(task_id: str, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    with LOCK, db() as conn:
        row = owned(conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone(), user)
        conn.execute("UPDATE tasks SET status='cancelled',stage='cancelled',updated_at=? WHERE id=?", (utcnow(), task_id))
        result = dict(conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())
    audit(user, "agent.cancelled", f"task:{task_id}")
    return result


@app.get("/api/artifacts")
def artifacts(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = current_user(x_demo_user, x_demo_tenant)
    with db() as conn:
        rows = conn.execute("SELECT id,name,kind,size,created_at FROM artifacts WHERE tenant_id=? AND user_id=? ORDER BY created_at DESC", (user["tenant_id"], user["id"])).fetchall()
    return [dict(x) for x in rows]


@app.get("/api/artifacts/{artifact_id}/download")
def download_artifact(artifact_id: str, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> FileResponse:
    user = current_user(x_demo_user, x_demo_tenant)
    with db() as conn:
        row = owned(conn.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone(), user)
    audit(user, "artifact.download", f"artifact:{artifact_id}")
    return FileResponse(row["path"], filename=row["name"], media_type="text/markdown")


@app.post("/api/files")
async def upload_file(file: UploadFile = File(...), x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    raw = await file.read()
    if len(raw) > 2_000_000:
        raise HTTPException(413, "演示上传限制为 2 MB")
    artifact_id = str(uuid.uuid4())
    safe_name = re.sub(r"[^\w.\-\u4e00-\u9fff]", "_", file.filename or "upload.bin")
    path = ARTIFACT_DIR / f"{artifact_id}-{safe_name}"
    path.write_bytes(raw)
    with LOCK, db() as conn:
        conn.execute("INSERT INTO artifacts VALUES (?,?,?,?,?,?,?,?)", (artifact_id, user["tenant_id"], user["id"], safe_name, file.content_type or "application/octet-stream", len(raw), str(path), utcnow()))
    audit(user, "artifact.uploaded", f"artifact:{artifact_id}", {"name": safe_name, "size": len(raw)})
    return {"id": artifact_id, "name": safe_name, "size": len(raw), "status": "stored"}


@app.get("/api/admin/overview")
def admin_overview(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    with db() as conn:
        counts = {
            "conversations": conn.execute("SELECT count(*) FROM conversations WHERE tenant_id=?", (user["tenant_id"],)).fetchone()[0],
            "tasks": conn.execute("SELECT count(*) FROM tasks WHERE tenant_id=?", (user["tenant_id"],)).fetchone()[0],
            "artifacts": conn.execute("SELECT count(*) FROM artifacts WHERE tenant_id=?", (user["tenant_id"],)).fetchone()[0],
            "audit": conn.execute("SELECT count(*) FROM audit WHERE tenant_id=?", (user["tenant_id"],)).fetchone()[0],
        }
        audit_rows = conn.execute("SELECT action,resource,created_at FROM audit WHERE tenant_id=? ORDER BY created_at DESC LIMIT 8", (user["tenant_id"],)).fetchall()
    return {"tenant": user["tenant"], "counts": counts, "capacity": {"running": 1, "limit": user["tenant"]["quota"], "queue": 0}, "services": [{"name": "BFF", "status": "healthy"}, {"name": "Chat Worker", "status": "healthy"}, {"name": "Agent Scheduler", "status": "healthy"}, {"name": "Sandbox Controller", "status": "demo"}, {"name": "SkillHub / RAG", "status": "healthy"}], "audit": [dict(x) for x in audit_rows]}


@app.get("/api/events")
def events(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> StreamingResponse:
    user = current_user(x_demo_user, x_demo_tenant)
    data = [
        {"type": "lease_acquired", "message": "Scheduler 获取任务 Lease，fencing token=1"},
        {"type": "sandbox_ready", "message": "Sandbox Controller 创建隔离工作区"},
        {"type": "context_compiled", "message": "Context Compiler 编译租户策略、Memory、RAG 和近期消息"},
        {"type": "artifact_published", "message": "产物登记回平台，可按 Owner 权限下载"},
    ]
    audit(user, "events.viewed", "runtime:events")
    def stream():
        for item in data:
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream")


# Mount the static Canvas after API routes so `/api/*` is always handled by the BFF.
app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")

