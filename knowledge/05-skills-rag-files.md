# Skill、RAG 和文件产物

## Skill

Skill 描述可以重复使用的工作能力。当前页面支持查看和切换演示 Skill。生产 Skill 应具备版本、权限声明、工具白名单和发布审核。

## 本地知识检索

本地演示以仓库内 Markdown 资料作为知识源，通过中文双字词和英文词匹配返回片段。它展示检索链路，不等同于向量数据库或 RAGFlow。生产接入时要加入解析、分块、embedding、召回、排序和租户预算。

## Artifact

上传文件和 Agent 报告都保存为 Artifact，下载前校验 Owner。前端只拿 Artifact ID，不接触磁盘路径。

