# 智协 Agent · Harness 多租户通用 Agent 平台

这是根据企业项目实训开题报告、六个模块说明和“智协 Agent”交互原型整理的**可运行演示版**。它把原型中已有的 Chat、Agent、Skill、知识库、文件和控制台入口，补成一套可本地启动的 BFF + Harness 最小闭环。

> 当前仓库用于课程答辩和简历展示。模型调用、真实 RAGFlow、Docker Sandbox、PostgreSQL、Redis、MinIO 和 OpenHands 均由可替换适配层表示。默认模式使用本地规则演示，不会伪装成真实云服务。

![智协 Agent 工作台](docs/preview.svg)

## 已补充的六个模块

| 模块 | 演示实现 |
|---|---|
| 前端工作台与用户交互 | 参考 `智协Agent_交互原型.html` 的白色工作台布局，提供 Chat/Agent 双模式、上下文侧栏、任务状态、Skill、RAG、文件和管理台入口 |
| BFF 接入与平台治理 | REST API 统一入口、Demo 身份与租户上下文、Owner 校验、幂等字段、审计记录和模式受理 |
| 普通对话、上下文与记忆 | Context Compiler 演示，组织系统规则、租户、Checkpoint、Memory、近期对话、RAG 来源和文件 |
| Agent 调度与沙箱执行 | 持久任务、阶段状态机、Lease/fencing token、Scheduler → Sandbox → Skill → Artifact 的演示链 |
| Skill、RAG、工具与文件 | SkillHub 列表和安装状态、受控知识检索、文件上传、Artifact 登记和下载 |
| 管理台、测试、可靠性与部署 | 运行控制台、服务健康、容量、审计证据、SQLite 权威状态和 Compose 说明 |

## 快速启动

需要 Python 3.10 或更新版本。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py
```

打开 `http://127.0.0.1:8090`。

也可以用 Docker Compose 启动演示版：

```powershell
docker compose up --build bff
```

`postgres`、`redis` 和 `minio` 位于 `infra` profile 中，只用于说明生产替换点。它们不会被演示版代码自动连接。

当前演示账号通过请求头模拟，默认是 `user-qiu / tenant-acme`。页面右侧和 API 都只显示当前租户的资源。

## 适合答辩的演示流程

1. 在工作台发送“解释 Harness 多租户隔离怎么做”，展示 Chat、上下文分层和 RAG 来源。
2. 切换 Agent，发送“生成一份 Agent 任务演示报告”，展示任务受理和阶段状态。
3. 进入 Agent 任务，点击“推进演示”，依次展示 `queued → sandbox_create → skill_inject → agent_running → artifact_publish → completed`。
4. 在文件与产物中下载 `agent-result.md`，说明正式产物必须经 Artifact 登记。
5. 进入 Skill 商店安装或卸载能力，再打开我的知识库测试检索。
6. 在运行控制台和审计页面说明服务健康、租户容量和操作证据。

## 重要边界

- Canvas 只依赖 BFF，不直连模型、Scheduler、Sandbox、数据库或对象存储。
- Chat 不创建 Sandbox。复杂 Agent 任务才进入持久任务和隔离执行链。
- SQLite 在演示版中承担最终状态源。生产替换为 PostgreSQL，Redis 只承载实时事件，MinIO 负责对象文件。
- 当前 Agent 执行是安全的本地演示，不执行用户提交的任意代码，也不连接真实 Docker Socket。
- 上传文件、知识库配置和产物均绑定当前租户与用户，跨租户资源统一返回“资源不存在”。

## 目录

```text
backend/main.py        BFF、Chat、任务状态机、RAG、Artifact、管理接口
frontend/              参考智协 Agent 原型的可运行 Canvas 工作台
docs/                  架构、接口、答辩演示和隔离说明
scripts/               本地启动与检查脚本
data/                  演示数据库和产物目录，已加入 Git 忽略
```

## 后续接入真实基础设施

- 将 `context_for` 和 `demo_answer` 换成 Provider Adapter，连接 OpenAI 兼容接口或 Ollama。
- 将 `rag_search` 换成固定 RAGFlow MCP 适配器，并保留次数、大小和租户预算。
- 将 `advance_task` 接到真正的 Scheduler 和 Sandbox Controller。Controller 是唯一接触 Docker Socket 的组件。
- 将 SQLite 迁移为 PostgreSQL，将实时事件接入 Redis Stream，将 Artifact 存入 MinIO。
- 保留 Lease、fencing token、checkpoint、audit 和 Owner 过滤作为业务边界。

## 材料对应关系

六份模块说明、原型页面和演示视频的对应位置见 [`docs/module-mapping.md`](docs/module-mapping.md)。

