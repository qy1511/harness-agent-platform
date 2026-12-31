# 多租户隔离验收说明

演示账号 `user-qiu` 默认属于 `tenant-acme`。接口支持 `X-Demo-Tenant` 头切换到另一个演示租户，但普通成员不能任意切换租户。

所有会话、消息、任务和 Artifact 查询都同时过滤：

```text
tenant_id = current_tenant_id
user_id   = current_user_id
```

当资源不属于当前 Owner 时统一返回 404 风格的“资源不存在”，避免泄露其他租户是否存在该资源。

生产实现建议继续保留这条边界，并在 PostgreSQL 使用 RLS 或等价策略做数据库侧二次保护。对象存储使用租户前缀，下载通过 Artifact ID 进入权限链。Memory、Skill 安装、RAG 配置和任务容量也应沿用同一个租户上下文。
