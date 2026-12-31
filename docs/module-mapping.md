# 企业实训材料与仓库映射

本仓库根据企业实训材料、`智协Agent_交互原型.html` 和演示视频整理。前端沿用了原型的工作台、Chat/Agent 模式、知识库、Skill 和产物入口。后端当前是本地可运行的单进程实现，功能边界见 [`architecture.md`](architecture.md)。

| 材料 | 仓库落点 | 当前实现 |
|---|---|---|
| `01_前端工作台与用户交互.md` | `frontend/index.html`、`frontend/app.js`、`frontend/styles.css` | 工作台、Chat/Agent 切换、附件选择、上下文栏、结果和产物下载 |
| `02_BFF接入与平台治理.md` | `backend/main.py` | FastAPI 入口、内置演示身份映射、请求级 Owner 查询、SQLite 审计记录。请求头不是生产登录凭证，未实现真实认证 |
| `03_普通对话_上下文与记忆.md` | `context_for()`、`/api/chat`、工作台最近对话列表 | 近期消息、固定 Checkpoint/Memory 示例、本地资料检索和会话恢复；可选模型回答或根据检索片段组织的离线回答 |
| `04_Agent调度与沙箱执行.md` | `backend/agent_runtime.py`、`POST /api/agent/run` | 一次请求同步运行本地工具流程，或通过 OpenAI 兼容工具调用驱动模型。未实现独立 Scheduler、Lease 管理器或 Sandbox |
| `05_Skill_RAG_工具与文件能力.md` | `/api/skills`、`/api/rag/*`、`/api/files`、`/api/artifacts/*` | 本地 Skill 安装状态、Markdown 检索、受限文本文件读取、Artifact 登记和下载 |
| `06_管理台_测试_可靠性与部署.md` | `/api/admin/overview`、`docker-compose.yml` | 当前演示账号的统计、审计查询和本地容器启动样例；不是生产可靠性或 Sandbox 部署 |
| `智协Agent_交互原型.html` | `frontend/` | 侧栏导航、对话输入、知识库开关、Skill、附件和成果卡片 |
| `3ba407fdeeec555090299bf8d69718cd.mp4` | `docs/demo-script.md` | 交互顺序参考；演示项目提供本地流程，不依赖该视频播放 |

## Agent 一次执行流程

前端把任务提交到 `POST /api/agent/run`。BFF 使用内置演示身份映射创建任务记录，再调用 `run_agent()`。未配置模型时，本地工具执行器按固定流程检索知识、列出并读取允许的文件、生成并保存 Markdown Artifact。模型已配置时，OpenAI 兼容接口通过工具调用请求同一组 Python 工具，最多执行六轮。两种模式都会返回任务、结果、工具轨迹和 Artifact。

此流程在应用进程内同步运行。它体现了 Harness 工具边界和调用过程，但并没有启动容器、连接 Docker、运行 OpenHands 或实现隔离 Sandbox。

