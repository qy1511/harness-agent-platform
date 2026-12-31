# 当前实现架构

```mermaid
flowchart LR
  U[用户浏览器] --> C[Canvas 工作台]
  C --> B[FastAPI BFF]
  B --> H[内置演示身份映射]
  B --> CHAT[Chat 路由]
  B --> AR[Agent Runtime]
  CHAT -->|已配置时| LLM[OpenAI 兼容模型 API]
  CHAT -->|未配置时| LOCALCHAT[根据检索片段回答]
  AR -->|已配置时| LLM
  AR -->|未配置时| LOCAL[本地确定性工具流程]
  AR --> TOOLS[受控 Python 工具执行器]
  TOOLS --> RAG[本地 Markdown 检索]
  TOOLS --> DB[(SQLite)]
  TOOLS --> FS[本地 Artifact 目录]
```

## Chat 与 Agent

普通对话通过 `POST /api/chat`。服务端编译近期消息、项目上下文、检索结果和固定 Memory/Checkpoint 示例。配置了兼容模型时调用模型 API，未配置时根据本地命中的资料片段组织回答。工作台可查看并重新打开最近的持久化 Chat 会话。

Agent 通过 `POST /api/agent/run` 同步完成一次任务。服务端先写入任务记录，然后由 `backend/agent_runtime.py` 执行。离线模式自动执行知识搜索、当前工作区文件枚举、允许类型文件读取和 Markdown 产物发布。模型模式通过 OpenAI 兼容的 function/tool calling 请求这些工具，工具实际由应用进程内的 allowlist 执行器完成，最多六轮。两种模式都返回 `task`、`result`、`trace`、`artifact` 和 `execution_mode`。

## 数据与检索

- SQLite 保存对话、消息、任务、Artifact、Skill 安装状态和审计记录。
- 上传文件和生成报告保存在 `data/artifacts/`。
- 检索内容来自仓库内的本地 Markdown 项目资料，当前使用简单词项重合排序，不连接 RAGFlow 或向量数据库。
- Memory 和 Checkpoint 是固定示例内容，不会按用户长期学习或自动摘要。
- 配置远端模型时，提示内容、上下文和工具返回值会发送给 `.env` 中的模型服务。

## 身份和隔离边界

`X-Demo-User` 与 `X-Demo-Tenant` 由客户端直接提交，服务端用内置账号表模拟身份上下文。它们没有认证或签名，不能阻止用户伪造身份。数据查询中有按模拟 `tenant_id`、`user_id` 检查 Owner 的代码，但这只适用于演示数据，不能当作生产安全隔离。

任务执行留在 FastAPI 服务进程中。当前没有独立 worker、真实 Lease 获取与失效续约、fencing token 写入检查、资源配额调度，也没有 Docker 或其他 Sandbox。记录中的状态和运行序号只供本地演示和答辩观察。

## 后续生产化需要补齐

- 用经过验证的会话/JWT/OIDC 身份替代 `X-Demo-*`，并从可信身份恢复租户和权限。
- 为数据库查询和对象存储访问设计可审计的租户隔离策略。
- 将同步 Agent 调用接入可靠任务队列、独立 worker、真实 Lease 和 fencing 校验。
- 通过独立 Sandbox Controller 运行受限代码，不把宿主机目录或 Docker Socket 暴露给模型。
- 将本地词项检索、SQLite 和文件目录替换成经过授权的 RAG、数据库和对象存储服务。

