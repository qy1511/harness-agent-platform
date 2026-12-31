# Harness 架构说明

```mermaid
flowchart LR
  U[用户] --> C[Canvas 工作台]
  C --> B[BFF / Platform API]
  B --> CP[控制面\n租户 用户 角色 策略 配额 审计]
  B --> CH[Chat Worker\nContext Compiler Provider Memory]
  B --> SC[Agent Scheduler\nLease Capacity Fencing]
  SC --> SB[Sandbox Controller]
  SB --> OH[OpenHands / Agent Runtime]
  B --> X[SkillHub / RAG / Artifact]
  CH --> D[(PostgreSQL / SQLite Demo)]
  SC --> D
  B --> D
```

## 双执行链

普通 Chat 直接由 Chat Worker 组织上下文并调用模型，不创建 Sandbox。复杂 Agent 工作先落成持久任务，由 Scheduler 领取 Lease，推进到隔离工作区，注入 Skill，执行多步工作，最后登记 Artifact。

## 六层隔离

1. 身份隔离，用户与租户上下文由 BFF 恢复。
2. 数据隔离，核心资源查询同时过滤 `tenant_id + user_id`。
3. 记忆隔离，Context Compiler 只读取当前 Owner 的 Memory。
4. 能力隔离，Skill、RAG 配置和工具受安装状态与策略约束。
5. 文件隔离，Artifact 记录绑定租户，不暴露真实 Workspace 路径。
6. 资源隔离，任务由 Scheduler 管理配额，Sandbox 由 Controller 独占。

## 可靠性机制

- 任务先持久入库，再由执行单元领取。
- Lease 表示当前执行权，fencing token 防止旧执行器覆盖新结果。
- Chat 上下文包含近期原文、Checkpoint、Memory、RAG 和文件摘要。
- Artifact 只有发布登记后才能被用户下载。
- 审计记录覆盖 Chat、RAG、Skill、Task 和 Artifact 操作。

