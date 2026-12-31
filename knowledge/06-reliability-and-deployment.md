# 可靠性和部署

## 本地部署

FastAPI、SQLite 和本地文件目录构成单机演示服务。Docker Compose 可启动 BFF。PostgreSQL、Redis 和 MinIO 服务仅放在 `infra` profile 中，当前代码没有自动连接它们。

## 状态和审计

任务、消息、Artifact 和审计记录写入 SQLite。任务结果返回执行步骤和产物 ID。失败会把任务状态写为 failed，并向用户返回安全错误。

## 生产迁移

生产部署需要将 SQLite 换成 PostgreSQL，将对象文件迁移至 MinIO 或兼容存储，将任务事件放入可靠消息系统，并部署支持配额和网络策略的 Sandbox Controller。

