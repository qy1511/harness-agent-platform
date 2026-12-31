# 企业实训材料与仓库映射

本仓库根据企业实训材料、`智协Agent_交互原型.html` 和演示视频整理。原型中的工作台视觉和交互顺序被保留，后端补充了可运行的多租户演示闭环。

| 材料 | 仓库落点 | 展示重点 |
|---|---|---|
| `01_前端工作台与用户交互.md` | `frontend/index.html`、`frontend/app.js`、`frontend/styles.css` | 白色工作台、Chat/Agent 切换、快捷任务、上下文侧栏、任务结果 |
| `02_BFF接入与平台治理.md` | `backend/main.py` 的身份恢复、Owner 校验、审计和 API 路由 | BFF 统一入口、租户上下文、权限边界、平台治理 |
| `03_普通对话_上下文与记忆.md` | `context_for()`、`demo_answer()`、`/api/chat` | Context Compiler、Checkpoint、Memory、近期消息和 RAG 来源 |
| `04_Agent调度与沙箱执行.md` | `STAGES`、`create_task()`、`advance_task()` | 持久任务、Lease、fencing token、Sandbox 阶段和产物发布 |
| `05_Skill_RAG_工具与文件能力.md` | `/api/skills`、`/api/rag/*`、`/api/files`、`/api/artifacts/*` | Skill 安装、受控检索、文件登记、Artifact 下载 |
| `06_管理台_测试_可靠性与部署.md` | `/api/admin/overview`、`/api/events`、`docs/architecture.md`、`docker-compose.yml` | 健康检查、容量、审计、SSE 证据和部署替换点 |
| `智协Agent_交互原型.html` | `frontend/` | 侧栏导航、对话输入、知识库/Skill 选择和成果卡片 |
| `3ba407fdeeec555090299bf8d69718cd.mp4` | `docs/demo-script.md` | 作为交互节奏参考，仓库用可重复的本地演示流程代替视频依赖 |

## 原型与演示版的关系

原型页面适合展示产品流程。这个仓库在相同工作台路径上接入了 FastAPI BFF，增加了租户隔离、任务状态、Artifact 和审计记录。模型、RAG、调度器和 Sandbox 仍然使用演示适配层，便于本地启动和答辩演示。

