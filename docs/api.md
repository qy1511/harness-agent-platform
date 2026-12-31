# API 说明

当前服务默认是本地单进程应用。除模型配置接口外，API 使用 `X-Demo-User` 和 `X-Demo-Tenant` 请求头选择内置演示身份与工作区。这两个请求头由客户端直接提供，没有登录、签名或令牌验证，不能用于保护真实用户数据。

## 主要接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 检查服务状态，返回当前执行模式 |
| GET | `/api/config` | 返回模型供应方、模型名和是否已配置，不返回 API Key |
| POST | `/api/config/test` | 使用当前环境配置测试模型连接 |
| GET | `/api/me` | 返回当前模拟身份和工作区信息 |
| GET | `/api/conversations` | 列出当前模拟身份的会话 |
| POST | `/api/chat` | 普通对话，可调用已配置的模型；未配置时依据本地知识检索片段回答 |
| GET | `/api/conversations/{id}/messages` | 读取会话消息 |
| POST | `/api/agent/run` | 同步执行一次 Agent 任务，返回文本结果、工具轨迹和产物 |
| GET | `/api/tasks` | 列出当前模拟身份的任务记录 |
| GET | `/api/skills` | 列出 Skill 和当前模拟身份的安装状态 |
| POST | `/api/skills/{id}/toggle` | 切换当前模拟身份的 Skill 安装状态 |
| GET | `/api/rag/configs` | 返回本地演示知识库列表 |
| POST | `/api/rag/search` | 搜索本地知识库资料 |
| POST | `/api/files` | 上传文件并创建 Artifact 记录，单文件上限 2 MB |
| GET | `/api/artifacts` | 列出当前模拟身份可见的 Artifact |
| GET | `/api/artifacts/{id}/download` | 下载通过 Owner 查询的 Artifact |
| GET | `/api/admin/overview` | 返回演示运行概览和审计记录 |

## Agent 请求与响应

请求示例：

```json
{
  "prompt": "阅读选中的项目资料，整理关键风险并生成 Markdown 报告",
  "title": "项目资料风险整理",
  "skill_id": "skill-report",
  "file_ids": [],
  "knowledge_id": "kb-project"
}
```

`file_ids` 只接受当前请求模拟身份可访问的 Artifact ID。省略或传空数组时，Agent 的本地文件列表工具最多读取当前身份最近的 30 个上传文件元数据，不会自动把 Agent 自己生成的历史报告作为输入。可读取内容限制为 TXT、Markdown、CSV、JSON 和文本文件，单个文件最多 200 KB，交给 Agent 的正文最多 30,000 字符。

成功响应结构：

```json
{
  "task": { "id": "...", "status": "completed", "stage": "completed" },
  "result": "Agent 的文字结果",
  "trace": [{ "step": "search_knowledge", "label": "调用工具：search_knowledge" }],
  "artifact": { "id": "...", "name": "agent-result.md", "kind": "text/markdown" },
  "execution_mode": "local_demo"
}
```

未配置模型服务时，Agent 会运行本地确定性工具流程，搜索本地 Markdown 知识资料、读取允许访问的文本文件并登记一份报告。配置 OpenAI 兼容模型后，模型可以在最多六轮内选择同一组受控工具。`execution_mode` 为 `local_demo` 或 `model`。这条路由在当前实现中同步完成工作，不是后台 Scheduler、远端 Sandbox 或异步队列。

## 本地模型配置

复制 `.env.example` 为 `.env`，填写：

```dotenv
LLM_BASE_URL=https://api.example.com/v1
LLM_MODEL=your-model-name
LLM_API_KEY=your-key
```

`LLM_API_KEY` 对兼容本地 Ollama 的无认证服务可以留空。模型调用会把用户提示、Agent 上下文以及被调用工具的返回内容发送给 `LLM_BASE_URL` 指向的服务。不要把 `.env` 提交到 Git。
