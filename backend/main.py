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
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.agent_runtime import run_agent
from backend.llm import ProviderError, chat_completion, provider_config


ROOT = Path(__file__).resolve().parents[1]


def load_local_env() -> None:
    """Load a small .env file without replacing environment variables."""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


load_local_env()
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
    {"id": "kb-engineering", "name": "企业工程规范库", "docs": 4, "status": "synced", "description": "租户权限、上下文、工具和部署边界"},
    {"id": "kb-project", "name": "通用 Agent 项目资料库", "docs": 2, "status": "synced", "description": "Harness 平台架构和 Agent 执行设计"},
]


def load_local_knowledge() -> list[dict[str, Any]]:
    knowledge_dir = ROOT / "knowledge"
    categories = {
        "01-architecture.md": "kb-project",
        "04-agent-tools.md": "kb-project",
        "02-tenant-isolation.md": "kb-engineering",
        "03-context-and-chat.md": "kb-engineering",
        "05-skills-rag-files.md": "kb-engineering",
        "06-reliability-and-deployment.md": "kb-engineering",
    }
    results: list[dict[str, Any]] = []
    for filename, knowledge_id in categories.items():
        path = knowledge_dir / filename
        if not path.is_file():
            continue
        full_text = path.read_text(encoding="utf-8")
        document_title = next((line.removeprefix("# ").strip() for line in full_text.splitlines() if line.startswith("# ")), path.stem)
        for section in re.split(r"(?m)(?=^## )", full_text):
            text = "\n".join(line for line in section.splitlines() if not line.startswith("#")).strip()
            if not text:
                continue
            heading = next((line.removeprefix("## ").strip() for line in section.splitlines() if line.startswith("## ")), document_title)
            results.append({
                "title": f"{document_title} · {heading}",
                "snippet": re.sub(r"\s+", " ", text)[:900],
                "score": 0.5,
                "knowledge_id": knowledge_id,
            })
    return results


SOURCES = load_local_knowledge()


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
          artifact_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          execution_mode TEXT, result TEXT, trace TEXT NOT NULL DEFAULT '[]'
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
        CREATE TABLE IF NOT EXISTS skill_installs (
          tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, skill_id TEXT NOT NULL,
          installed INTEGER NOT NULL, updated_at TEXT NOT NULL,
          PRIMARY KEY (tenant_id,user_id,skill_id)
        );
        CREATE TABLE IF NOT EXISTS tenant_fences (
          tenant_id TEXT PRIMARY KEY, token INTEGER NOT NULL
        );
        """
    )
    task_columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
    if "execution_mode" not in task_columns:
        conn.execute("ALTER TABLE tasks ADD COLUMN execution_mode TEXT")
    if "result" not in task_columns:
        conn.execute("ALTER TABLE tasks ADD COLUMN result TEXT")
    if "trace" not in task_columns:
        conn.execute("ALTER TABLE tasks ADD COLUMN trace TEXT NOT NULL DEFAULT '[]'")
    return conn


def current_user(x_demo_user: str | None, x_demo_tenant: str | None) -> dict[str, Any]:
    user_id = x_demo_user or "user-qiu"
    if user_id not in USERS:
        raise HTTPException(401, "未知的演示账号")
    user = USERS[user_id].copy()
    if x_demo_tenant and x_demo_tenant != user["tenant_id"]:
        raise HTTPException(403, "该演示账号不属于请求的工作区")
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


def user_skills(user: dict[str, Any]) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            "SELECT skill_id,installed FROM skill_installs WHERE tenant_id=? AND user_id=?",
            (user["tenant_id"], user["id"]),
        ).fetchall()
    overrides = {row["skill_id"]: bool(row["installed"]) for row in rows}
    return [{**skill, "installed": overrides.get(skill["id"], skill["installed"])} for skill in SKILLS]


def next_fencing_token(conn: sqlite3.Connection, tenant_id: str) -> int:
    row = conn.execute("SELECT token FROM tenant_fences WHERE tenant_id=?", (tenant_id,)).fetchone()
    token = (int(row["token"]) if row else 0) + 1
    conn.execute(
        "INSERT INTO tenant_fences (tenant_id,token) VALUES (?,?) "
        "ON CONFLICT(tenant_id) DO UPDATE SET token=excluded.token",
        (tenant_id, token),
    )
    return token


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=8000)
    mode: str = Field(default="chat", pattern="^(chat|agent)$")
    model: str = "Enterprise LLM · Standard"
    knowledge_id: str | None = "kb-engineering"
    skill_id: str | None = None
    file_names: list[str] = []
    idempotency_key: str | None = None


class AgentRunRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    title: str = Field(default="企业资料任务", max_length=120)
    skill_id: str | None = "skill-report"
    file_ids: list[str] = Field(default_factory=list, max_length=20)
    knowledge_id: str | None = "kb-engineering"


class RAGRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    knowledge_id: str = "kb-engineering"


def context_for(user: dict[str, Any], conversation_id: str, request: ChatRequest) -> dict[str, Any]:
    with db() as conn:
        recent = conn.execute("SELECT role,content FROM messages WHERE conversation_id=? ORDER BY created_at DESC LIMIT 6", (conversation_id,)).fetchall()
    recent = list(reversed([dict(x) for x in recent]))
    memory = ["用户偏好工程化、可解释的方案", "当前项目关注云端多租户通用 Agent Harness"]
    hits = search_knowledge_items(request.message, request.knowledge_id, user["tenant_id"])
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
    sources = ctx["retrieval"]
    if not sources:
        return (
            f"我在当前工作区（{ctx['tenant']['name']}）检索了已启用的演示知识库，但没有找到与这条问题直接匹配的内容。"
            "你可以试试“多租户隔离”“Agent 工具调用”“文件与产物”这类项目主题，"
            "或切换到 Agent 模式让系统生成带检索证据的任务报告。"
        )
    excerpts = "\n\n".join(
        f"**{item['title']}**\n{item['snippet'][:420]}" for item in sources[:3]
    )
    return (
        f"我在当前工作区（{ctx['tenant']['name']}）检索到 {len(sources)} 条相关项目资料。"
        f"\n\n{excerpts}\n\n"
        "以上内容来自当前启用的本地演示知识库。需要把资料整理成检查清单、任务拆解或可下载报告时，"
        "切换到 Agent 模式后描述目标即可。"
    )


def search_knowledge_items(query: str, knowledge_id: str | None, tenant_id: str) -> list[dict[str, Any]]:
    if not knowledge_id:
        return []
    if not any(item["id"] == knowledge_id for item in KNOWLEDGE):
        raise HTTPException(404, "知识库不存在或当前租户无权访问。")
    lowered = query.lower()
    terms = set(re.findall(r"[a-z0-9_]+", lowered))
    for phrase in re.findall(r"[\u4e00-\u9fff]+", lowered):
        if len(phrase) == 1:
            terms.add(phrase)
        else:
            terms.update(phrase[index : index + 2] for index in range(len(phrase) - 1))
    ranked = []
    for item in SOURCES:
        if item.get("knowledge_id") != knowledge_id:
            continue
        text = (item["title"] + " " + item["snippet"]).lower()
        overlap = sum(1 for term in terms if term in text)
        if overlap or not terms:
            ranked.append({**item, "score": round(min(0.99, item["score"] + overlap / max(1, len(terms)) * 0.45), 2), "tenant_id": tenant_id})
    for item in ranked:
        item.pop("knowledge_id", None)
    return sorted(ranked, key=lambda item: item["score"], reverse=True)[:4]


def create_artifact(user: dict[str, Any], name: str, content: str, kind: str = "text/markdown") -> dict[str, Any]:
    artifact_id = str(uuid.uuid4())
    safe_name = re.sub(r"[^\w.\-\u4e00-\u9fff]", "_", name or "agent-result.md")[:120]
    if not safe_name.lower().endswith(".md"):
        safe_name += ".md"
    path = ARTIFACT_DIR / f"{artifact_id}-{safe_name}"
    encoded = content.encode("utf-8")
    path.write_bytes(encoded)
    created_at = utcnow()
    with LOCK, db() as conn:
        conn.execute(
            "INSERT INTO artifacts VALUES (?,?,?,?,?,?,?,?)",
            (artifact_id, user["tenant_id"], user["id"], safe_name, kind, len(encoded), str(path), created_at),
        )
    audit(user, "artifact.created", f"artifact:{artifact_id}", {"name": safe_name, "size": len(encoded)})
    return {"id": artifact_id, "name": safe_name, "kind": kind, "size": len(encoded), "created_at": created_at}


@app.get("/api/health")
def health() -> dict[str, Any]:
    config = provider_config()
    return {"status": "ok", "service": "harness-agent-platform", "mode": "model" if config["configured"] else "local_demo", "time": utcnow()}


@app.get("/api/config")
def public_config() -> dict[str, Any]:
    config = provider_config()
    return {
        "configured": config["configured"],
        "provider": config["provider"],
        "model": config["model"],
        "api_key_configured": config["api_key_configured"],
        "execution_mode": "model" if config["configured"] else "local_demo",
    }


@app.post("/api/config/test")
def test_model_config() -> dict[str, Any]:
    try:
        response = chat_completion(
            [
                {"role": "system", "content": "Reply with only the word READY."},
                {"role": "user", "content": "Connection test"},
            ],
            temperature=0,
        )
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from None
    config = provider_config()
    return {"status": "connected", "provider": config["provider"], "model": config["model"], "reply": (response.get("content") or "").strip()[:100]}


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
    config = provider_config()
    if config["configured"]:
        messages_for_model: list[dict[str, Any]] = [{"role": "system", "content": ctx["system"] + "\n\n受控上下文：" + json.dumps(ctx, ensure_ascii=False)}]
        messages_for_model.extend(ctx["recent"])
        messages_for_model.append({"role": "user", "content": req.message})
        try:
            answer = (chat_completion(messages_for_model, temperature=0.3).get("content") or "").strip()
        except ProviderError as exc:
            raise HTTPException(502, str(exc)) from None
        execution_mode = "model"
    else:
        answer = demo_answer(req, ctx)
        execution_mode = "local_demo"
    with LOCK, db() as conn:
        meta = {"sources": ctx["retrieval"], "context": ctx, "mode": req.mode, "execution_mode": execution_mode}
        conn.execute("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), conversation_id, user["tenant_id"], user["id"], "assistant", answer, json.dumps(meta, ensure_ascii=False), utcnow()))
        conn.execute("UPDATE conversations SET updated_at=? WHERE id=?", (utcnow(), conversation_id))
    audit(user, "chat.completed", f"conversation:{conversation_id}", {"mode": req.mode, "knowledge_id": req.knowledge_id})
    return {"conversation_id": conversation_id, "message": answer, "sources": ctx["retrieval"], "context": ctx, "status": "completed", "mode": req.mode, "execution_mode": execution_mode}


@app.get("/api/conversations/{conversation_id}/messages")
def messages(conversation_id: str, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = current_user(x_demo_user, x_demo_tenant)
    with db() as conn:
        owned(conn.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone(), user)
        rows = conn.execute("SELECT * FROM messages WHERE conversation_id=? ORDER BY created_at", (conversation_id,)).fetchall()
    return [{**dict(r), "meta": json.loads(r["meta"])} for r in rows]


@app.get("/api/skills")
def skills(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> list[dict[str, Any]]:
    return user_skills(current_user(x_demo_user, x_demo_tenant))


@app.post("/api/skills/{skill_id}/toggle")
def toggle_skill(skill_id: str, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    skill = next((x for x in SKILLS if x["id"] == skill_id), None)
    if not skill:
        raise HTTPException(404, "Skill 不存在")
    current = next(item for item in user_skills(user) if item["id"] == skill_id)
    installed = not current["installed"]
    with LOCK, db() as conn:
        conn.execute(
            "INSERT INTO skill_installs (tenant_id,user_id,skill_id,installed,updated_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT(tenant_id,user_id,skill_id) DO UPDATE SET installed=excluded.installed,updated_at=excluded.updated_at",
            (user["tenant_id"], user["id"], skill_id, int(installed), utcnow()),
        )
    audit(user, "skill.toggled", f"skill:{skill_id}", {"installed": installed})
    return {**skill, "installed": installed}


@app.get("/api/rag/configs")
def rag_configs(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = current_user(x_demo_user, x_demo_tenant)
    return [{**k, "owner": user["tenant_id"], "credential": "protected"} for k in KNOWLEDGE]


@app.post("/api/rag/search")
def rag_search(req: RAGRequest, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    hits = search_knowledge_items(req.query, req.knowledge_id, user["tenant_id"])
    audit(user, "rag.search", f"knowledge:{req.knowledge_id}", {"query": req.query, "hits": len(hits)})
    return {"query": req.query, "knowledge_id": req.knowledge_id, "hits": hits[:3], "limited": True}


@app.post("/api/agent/run")
def run_agent_task(req: AgentRunRequest, x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> dict[str, Any]:
    user = current_user(x_demo_user, x_demo_tenant)
    selected_ids = set(req.file_ids)
    selected_skill = None
    if req.skill_id:
        selected_skill = next((item for item in user_skills(user) if item["id"] == req.skill_id), None)
        if not selected_skill:
            raise HTTPException(404, "Skill 不存在")
        if not selected_skill["installed"]:
            raise HTTPException(409, "请先在 Skill 商店安装这个 Skill")
    with LOCK, db() as conn:
        if selected_ids:
            for artifact_id in selected_ids:
                owned(conn.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone(), user)
        task_id = str(uuid.uuid4())
        now = utcnow()
        fencing_token = next_fencing_token(conn, user["tenant_id"])
        conn.execute(
            "INSERT INTO tasks (id,tenant_id,user_id,title,prompt,status,stage,fencing_token,lease_owner,artifact_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (task_id, user["tenant_id"], user["id"], req.title.strip() or "企业资料任务", req.prompt, "running", "queued", fencing_token, "local-agent-runtime", None, now, now),
        )

    task_context = {
        "tenant": {"id": user["tenant_id"], "name": user["tenant"]["name"]},
        "user": {"id": user["id"], "name": user["name"], "role": user["role"]},
        "knowledge_id": req.knowledge_id,
        "skill": {"id": selected_skill["id"], "name": selected_skill["name"], "summary": selected_skill["summary"]} if selected_skill else None,
        "artifact_name": f"agent-result-{task_id[:8]}.md",
        "file_ids": sorted(selected_ids),
        "policy": "Tools only access rows owned by current tenant and user.",
    }

    def execute_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name == "search_knowledge":
            query = str(arguments.get("query", ""))[:1000]
            knowledge_id = arguments.get("knowledge_id") or req.knowledge_id
            hits = search_knowledge_items(query, knowledge_id, user["tenant_id"])
            audit(user, "agent.tool.search_knowledge", f"knowledge:{knowledge_id}", {"hits": len(hits)})
            return {"hits": [{k: v for k, v in hit.items() if k != "tenant_id"} for hit in hits]}
        if name == "list_workspace_files":
            with db() as conn:
                if selected_ids:
                    placeholders = ",".join("?" for _ in selected_ids)
                    rows = conn.execute(
                        f"SELECT id,name,kind,size,created_at FROM artifacts WHERE tenant_id=? AND user_id=? AND id IN ({placeholders}) ORDER BY created_at DESC",
                        (user["tenant_id"], user["id"], *selected_ids),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT id,name,kind,size,created_at FROM artifacts "
                        "WHERE tenant_id=? AND user_id=? "
                        "AND id NOT IN (SELECT artifact_id FROM tasks WHERE artifact_id IS NOT NULL) "
                        "ORDER BY created_at DESC LIMIT 30",
                        (user["tenant_id"], user["id"]),
                    ).fetchall()
            return {"files": [dict(row) for row in rows]}
        if name == "read_workspace_file":
            artifact_id = str(arguments.get("artifact_id", ""))
            if selected_ids and artifact_id not in selected_ids:
                raise ValueError("此文件不在用户本次选择的附件中。")
            with db() as conn:
                row = owned(conn.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone(), user)
            suffix = Path(row["name"]).suffix.lower()
            if suffix not in {".txt", ".md", ".csv", ".json", ".log"} and not str(row["kind"]).startswith("text/"):
                raise ValueError("当前演示 Agent 仅能读取 TXT、Markdown、CSV、JSON 和文本文件。")
            if int(row["size"]) > 200_000:
                raise ValueError("文件超过演示读取大小上限 200 KB。")
            content = Path(row["path"]).read_text(encoding="utf-8", errors="replace")
            return {"id": row["id"], "name": row["name"], "content": content[:30_000]}
        if name == "publish_report":
            report_title = str(arguments.get("title", "agent-result.md"))[:120]
            content = str(arguments.get("content", "")).strip()
            if not content:
                raise ValueError("报告内容不能为空。")
            if len(content.encode("utf-8")) > 250_000:
                raise ValueError("报告超过演示版 250 KB 大小上限。")
            return create_artifact(user, report_title, content)
        raise ValueError("Agent 请求了未登记的工具。")

    config = provider_config()
    try:
        result = run_agent(
            req.prompt,
            task_context,
            execute_tool,
            chat_completion if config["configured"] else None,
        )
    except ProviderError as exc:
        with LOCK, db() as conn:
            conn.execute("UPDATE tasks SET status='failed',stage='failed',updated_at=? WHERE id=?", (utcnow(), task_id))
        audit(user, "agent.failed", f"task:{task_id}", {"reason": str(exc)})
        raise HTTPException(502, str(exc)) from None
    except Exception as exc:
        with LOCK, db() as conn:
            conn.execute("UPDATE tasks SET status='failed',stage='failed',updated_at=? WHERE id=?", (utcnow(), task_id))
        audit(user, "agent.failed", f"task:{task_id}", {"reason": str(exc)[:500]})
        raise HTTPException(500, "Agent 执行失败，请查看服务日志后重试。") from None

    artifact = result["artifact"]
    trace = result["trace"]
    with LOCK, db() as conn:
        conn.execute(
            "UPDATE tasks SET status='completed',stage='completed',artifact_id=?,execution_mode=?,result=?,trace=?,updated_at=? WHERE id=?",
            (artifact["id"], result["execution_mode"], result["result"], json.dumps(trace, ensure_ascii=False), utcnow(), task_id),
        )
        task = dict(conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())
    task["trace"] = json.loads(task.get("trace") or "[]")
    audit(user, "agent.completed", f"task:{task_id}", {"execution_mode": result["execution_mode"], "artifact_id": artifact["id"]})
    return {"task": task, "result": result["result"], "trace": trace, "artifact": artifact, "execution_mode": result["execution_mode"]}


@app.get("/api/tasks")
def tasks(x_demo_user: str | None = Header(default=None), x_demo_tenant: str | None = Header(default=None)) -> list[dict[str, Any]]:
    user = current_user(x_demo_user, x_demo_tenant)
    with db() as conn:
        rows = conn.execute("SELECT * FROM tasks WHERE tenant_id=? AND user_id=? ORDER BY updated_at DESC", (user["tenant_id"], user["id"])).fetchall()
    return [dict(x) for x in rows]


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
    return FileResponse(row["path"], filename=row["name"], media_type=row["kind"] or "application/octet-stream")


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
        running = conn.execute("SELECT count(*) FROM tasks WHERE tenant_id=? AND user_id=? AND status='running'", (user["tenant_id"], user["id"])).fetchone()[0]
        queued = conn.execute("SELECT count(*) FROM tasks WHERE tenant_id=? AND user_id=? AND status='queued'", (user["tenant_id"], user["id"])).fetchone()[0]
        audit_rows = conn.execute("SELECT action,resource,created_at FROM audit WHERE tenant_id=? ORDER BY created_at DESC LIMIT 8", (user["tenant_id"],)).fetchall()
    return {
        "tenant": user["tenant"],
        "counts": counts,
        "capacity": {"running": running, "limit": user["tenant"]["quota"], "queue": queued},
        "services": [
            {"name": "BFF", "status": "healthy"},
            {"name": "Chat / Agent Runtime", "status": "healthy"},
            {"name": "本地知识检索", "status": "healthy"},
            {"name": "云模型 Provider", "status": "connected" if provider_config()["configured"] else "optional"},
            {"name": "隔离 Sandbox", "status": "not configured"},
        ],
        "audit": [dict(x) for x in audit_rows],
    }


# Mount the static Canvas after API routes so `/api/*` is always handled by the BFF.
app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")

