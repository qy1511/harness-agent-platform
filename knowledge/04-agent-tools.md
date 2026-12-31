# Agent 调度、工具和任务执行

## Agent 运行

Agent 一次请求会创建持久任务，调用工具并记录执行轨迹，随后更新任务状态和产物 ID。配置真实模型后由模型选择工具；离线演示模式按固定安全流程调用相同工具。

## 当前工具

- `search_knowledge` 在当前租户启用的本地知识条目中检索。
- `list_workspace_files` 列出当前用户可访问的 Artifact。
- `read_workspace_file` 读取文本、Markdown、CSV、JSON 或日志文件，限制文件类型和大小。
- `publish_report` 将 Markdown 内容保存为 Artifact。

## 执行安全

演示 Agent 不接受 shell、Python、任意网络请求或 Docker Socket 工具。未知工具会被拒绝。生产系统应由 Sandbox Controller 管理容器、资源配额、网络出口和清理策略。

