# 智协 Agent

面向企业知识与任务协作的多租户 Agent 项目。仓库包含可启动的 Web 工作台、FastAPI BFF、SQLite 数据库、受控工具运行时、文件产物和可选的真实模型接入。

![智协 Agent 工作台](docs/preview.svg)

## 克隆后即可演示

本地模式不需要 API Key、Docker 或外部服务。Chat 可以直接问答，Agent 会自动执行知识检索、查询当前工作区文本文件、生成 Markdown 报告并登记为可下载产物。执行记录会显示在页面中，整个过程一次提交即可完成。

### Windows PowerShell

需要 Python 3.10 或更新版本。

```powershell
git clone https://github.com/qy1511/harness-agent-platform.git
cd harness-agent-platform
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py
```

浏览器打开 `http://127.0.0.1:8090`。

### Docker Compose

```powershell
docker compose up --build bff
```

打开同一个地址 `http://127.0.0.1:8090`。Compose 默认启动完整本地演示应用。PostgreSQL、Redis 和 MinIO 只在 `infra` profile 中提供基础设施展示，不会被当前应用自动连接。

## 两种 Agent 运行方式

### 本地可运行模式

不配置模型时，系统会明确显示“本地演示 Agent”。它仍会实际执行受控工具链，不会只返回固定成功提示。

1. 读取当前租户和用户上下文。
2. 搜索项目知识库条目。
3. 查询当前 Owner 可访问的工作区文件。文本、Markdown、CSV 和 JSON 文件可被读取。
4. 生成 Markdown 任务报告并写入 Artifact。
5. 返回执行步骤和下载入口。

此模式用于没网络凭据时的课程演示，报告会说明当前处于本地演示模式。

### 真实模型模式

支持 OpenAI-compatible Chat Completions 服务，包括 OpenAI、DeepSeek 和 Ollama 兼容接口。模型凭据仅由后端读取，不会发给浏览器。

复制 `.env.example` 为 `.env`，填写服务地址和模型名。云端服务再填 API Key。

```dotenv
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_API_KEY=填入你自己的密钥
LLM_MODEL=deepseek-chat
```

Ollama 示例。先在本机安装并启动 Ollama，再把模型名改成已下载的模型。

```dotenv
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_API_KEY=
LLM_MODEL=qwen3:8b
```

Docker Compose 容器连接 Windows 主机上的 Ollama 时，把地址写为 `http://host.docker.internal:11434/v1`。

保存后重启应用。页面会显示所用运行方式，可通过 `POST /api/config/test` 检查模型连接。真实模型 Agent 可以调用 `search_knowledge`、`list_workspace_files`、`read_workspace_file` 和 `publish_report` 工具。模型服务不可用时会显示错误，不会悄悄伪装成模型成功。

## 项目功能

| 模块 | 已实现内容 |
| --- | --- |
| 前端工作台与用户交互 | 参考 `智协Agent_交互原型.html` 的白色布局和对话路径，提供快捷任务、Chat/Agent 模式、知识库、模型状态、文件选择、执行结果和产物下载 |
| BFF 接入与平台治理 | FastAPI 统一入口、演示用户/租户映射、Owner 资源归属检查、模型配置状态、审计记录 |
| 普通对话、上下文与记忆 | Chat 历史列表和恢复、Context Compiler 演示、固定 Memory/Checkpoint 和检索来源；配置模型后由后端调用兼容 API |
| Agent Runtime 与任务记录 | 一次请求完成工具流程、展示执行轨迹、记录任务状态并发布 Artifact。执行器不运行任意用户代码 |
| Skill、RAG、工具与文件 | 知识检索、Skill 安装演示、文本文件上传/读取、报告生成和租户内下载 |
| 管理台、测试、可靠性与部署 | 服务状态、容量概览、审计、SQLite 持久化、Docker Compose 运行入口 |

完整材料映射见 [`docs/module-mapping.md`](docs/module-mapping.md)。答辩流程见 [`docs/demo-script.md`](docs/demo-script.md)。

## 演示流程

1. 进入工作台，点“制度检查”快捷卡片，观察 Chat 回复和知识来源。
2. 点快捷任务卡或切换 Agent，输入“根据项目资料整理一个架构说明并生成报告”。一次提交会自动显示知识检索、文件读取和 Artifact 发布步骤。
3. 点“添加文件”选择 `.txt`、`.md`、`.csv` 或 `.json`。带附件发送时工作台会切换到 Agent 模式并读取附件。离线模式会把实际文件片段写进报告，配置兼容模型后可生成语义总结。
4. 在“文件与产物”中下载生成的 Markdown 报告。
5. 查看 Agent 任务、Skill、知识库、运行控制台和审计页面。

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 服务和执行方式状态 |
| GET | `/api/config` | 不含密钥的模型配置状态 |
| POST | `/api/config/test` | 测试模型连接 |
| POST | `/api/chat` | Chat 问答 |
| POST | `/api/agent/run` | 一次请求完成 Agent 任务和产物发布 |
| GET | `/api/tasks` | 当前模拟身份的任务列表 |
| GET | `/api/skills` | Skill 列表 |
| GET | `/api/rag/configs` | 知识库列表 |
| POST | `/api/rag/search` | 知识检索 |
| POST | `/api/files` | 上传工作区文件 |
| GET | `/api/artifacts` | 当前模拟身份的文件和产物 |
| GET | `/api/admin/overview` | 运行控制台数据 |

交互式接口文档在 `http://127.0.0.1:8090/docs`。

## 运行边界

- 默认身份通过 `X-Demo-User` 和 `X-Demo-Tenant` 请求头模拟，只适合本地展示。
- SQLite 和本地文件目录供课程演示使用。当前并未接通 PostgreSQL、Redis、MinIO、RAGFlow 或隔离容器。
- 本地知识库是仓库内置的项目演示资料。上传文件按租户和用户权限存取。
- Agent 工具只允许知识检索、文件列表/读取和报告发布，不执行用户代码，也不访问 Docker Socket。
- 生产部署还需要真实登录鉴权、租户策略、对象存储和 Sandbox Controller。

## 目录

```text
backend/main.py          FastAPI BFF 和 API
backend/llm.py           OpenAI-compatible 模型适配器
backend/agent_runtime.py Agent 工具循环和离线可运行演示
frontend/                智协 Agent 工作台
docs/                    架构、接口、隔离、演示和材料映射
docker-compose.yml       本地演示和可选基础设施编排
```
