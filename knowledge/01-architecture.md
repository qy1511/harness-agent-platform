# Harness 平台架构

## 目标

智协 Agent 面向企业知识和任务协同，把普通对话与多步任务放在同一个工作台中。平台采用 Harness 思路将身份、上下文、工具、执行环境、状态和产物组织起来。

## 核心组件

- Canvas 工作台负责用户交互，只调用 BFF。
- BFF 负责身份和租户上下文、权限检查、请求校验、审计和 API 适配。
- Chat Worker 组织上下文并调用模型，处理短时对话。
- Agent Runtime 通过受控工具处理多步工作。
- SkillHub 登记能力包，RAG 提供知识检索，Artifact 保存输入和输出文件。
- Scheduler 与 Sandbox Controller 是生产环境中的隔离执行边界。

## 双执行路径

Chat 不创建执行工作区，负责检索增强问答。Agent 任务持久化后，根据任务上下文调用知识、文件和报告工具，最终将文件登记为 Artifact。

