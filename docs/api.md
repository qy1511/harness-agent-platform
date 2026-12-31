# API 约定

所有接口都可以通过 `X-Demo-User` 和 `X-Demo-Tenant` 头模拟当前用户和租户。正式系统应替换为经过验证的登录态和租户上下文。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | BFF 健康检查 |
| GET | `/api/me` | 当前用户、角色和租户 |
| GET | `/api/conversations` | 当前 Owner 的会话 |
| POST | `/api/chat` | 受理普通 Chat，返回上下文与来源 |
| GET | `/api/conversations/{id}/messages` | 读取会话消息 |
| GET | `/api/tasks` | 当前 Owner 的 Agent 任务 |
| POST | `/api/tasks` | 创建 Agent 任务 |
| POST | `/api/tasks/{id}/advance` | 推进演示状态机 |
| POST | `/api/tasks/{id}/cancel` | 取消任务 |
| GET | `/api/skills` | SkillHub 列表 |
| POST | `/api/skills/{id}/toggle` | 安装或卸载演示 Skill |
| GET | `/api/rag/configs` | 当前租户可用知识库 |
| POST | `/api/rag/search` | 受控知识检索 |
| POST | `/api/files` | 上传 Artifact |
| GET | `/api/artifacts` | 当前 Owner 的文件和产物 |
| GET | `/api/artifacts/{id}/download` | Owner 校验后的下载 |
| GET | `/api/admin/overview` | 运行控制台聚合数据 |
| GET | `/api/events` | SSE 形式的演示运行证据 |

