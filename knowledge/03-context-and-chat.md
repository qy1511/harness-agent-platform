# 普通对话、上下文与记忆

## Context Compiler

对话请求进入模型前，服务端组合系统规则、租户上下文、近期会话、Memory、检索片段和当前附件信息。敏感密钥不进入模型提示词或浏览器。

## Chat Worker

Chat Worker 使用兼容 Chat Completions 的 Provider Adapter。模型服务不可用时返回明确错误。未配置模型时，Chat 使用标注为本地演示模式的规则回答。

## Memory 和 Checkpoint

当前课程项目将稳定事实和会话摘要作为演示结构。持久化 Memory、压缩策略和 checkpoint 恢复需要在生产版本中进一步接入。

