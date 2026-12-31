"""Small tool-using agent runtime with a useful, deterministic offline demo."""

from __future__ import annotations

import json
from typing import Any, Callable


TOOL_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": "Search the current tenant's project knowledge base.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "knowledge_id": {"type": "string"},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_workspace_files",
            "description": "List files that belong to the current user and tenant.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_workspace_file",
            "description": "Read a text file by its artifact ID from the current user's workspace.",
            "parameters": {
                "type": "object",
                "properties": {"artifact_id": {"type": "string"}},
                "required": ["artifact_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "publish_report",
            "description": "Save a Markdown report as a downloadable tenant-scoped artifact.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["title", "content"],
                "additionalProperties": False,
            },
        },
    },
]


ToolExecutor = Callable[[str, dict[str, Any]], dict[str, Any]]
ChatCompletion = Callable[..., dict[str, Any]]


def _report_markdown(prompt: str, context: dict[str, Any], sources: list[dict[str, Any]], files: list[dict[str, Any]]) -> str:
    tenant = context.get("tenant", {}).get("name", "当前租户")
    clean_prompt = " ".join(prompt.split())
    skill = context.get("skill") or {}
    lines = [
        f"# Agent 任务报告：{clean_prompt[:48]}",
        "",
        f"- 执行空间：{tenant}",
        "- 执行方式：本地离线 Agent（检索与文件整理）",
        f"- 使用能力：{skill.get('name', '默认任务流程')}",
        "",
        "## 用户目标",
        "",
        clean_prompt,
        "",
        "## 执行记录",
        "",
        "1. 在当前租户选择的知识库中检索任务相关内容。",
        "2. 列出当前用户可访问的文件，并读取可读取的文本文件片段。",
        "3. 将检索结果和文件片段整理到本报告。",
        "",
        "## 知识库命中",
        "",
    ]
    if sources:
        for item in sources:
            lines.extend(
                [
                    f"### {item.get('title', '资料来源')}",
                    "",
                    item.get("snippet", "无可展示的内容片段。"),
                    "",
                    f"相关度：{item.get('score', '未提供')}",
                    "",
                ]
            )
    else:
        lines.extend(["当前检索没有命中知识库条目。", ""])
    lines.extend(["## 工作区文件", ""])
    if files:
        for item in files:
            lines.append(f"### {item.get('name', 'unnamed')}")
            lines.append("")
            lines.append(f"类型：{item.get('kind', 'file')}，大小：{item.get('size', 0)} 字节。")
            if item.get("excerpt"):
                excerpt = str(item["excerpt"]).strip()[:500]
                lines.extend(["", "读取片段：", "", "```text", excerpt, "```"])
            else:
                lines.append("文件已登记，但当前离线演示流程未读取其内容。")
            lines.append("")
    else:
        lines.append("当前工作区没有已登记文件。")
    lines.extend(
        [
            "",
            "## 结果说明",
            "",
            "本报告只整理了上面列出的实际检索条目和文件片段。当前未配置真实模型，因此离线模式不会对资料做生成式归纳，也不会把未检索到的内容补写成事实。",
            "",
            "## 下一步",
            "",
            "如需完整摘要、对比分析或按格式撰写，请在 `.env` 中配置支持工具调用的模型服务后重新运行任务。若检索为空，可先选择正确的知识库或上传可读取的文本文件。",
        ]
    )
    return "\n".join(lines)


def run_agent(
    prompt: str,
    context: dict[str, Any],
    tool_executor: ToolExecutor,
    chat_completion: ChatCompletion | None = None,
    max_rounds: int = 6,
) -> dict[str, Any]:
    """Run the configured model agent or a deterministic local tool workflow."""
    trace: list[dict[str, str]] = [
        {"step": "context_compiled", "label": "编译租户、用户和任务上下文"},
    ]

    if chat_completion is None:
        trace.append({"step": "plan_created", "label": "生成本地演示执行计划"})
        search = tool_executor("search_knowledge", {"query": prompt})
        trace.append({"step": "knowledge_searched", "label": f"检索知识库，命中 {len(search.get('hits', []))} 条资料"})
        files_result = tool_executor("list_workspace_files", {})
        files = files_result.get("files", [])
        trace.append({"step": "files_listed", "label": f"查询当前工作区文件清单，共 {len(files)} 个文件"})
        readable = [item for item in files if str(item.get("kind", "")).startswith("text/") or str(item.get("name", "")).lower().endswith((".txt", ".md", ".csv", ".json", ".log"))]
        for item in readable[:3]:
            try:
                file_result = tool_executor("read_workspace_file", {"artifact_id": item["id"]})
                item["excerpt"] = str(file_result.get("content", ""))[:500]
                trace.append({"step": "read_workspace_file", "label": f"读取文件：{item.get('name', 'workspace file')}"})
            except Exception:
                trace.append({"step": "file_read_skipped", "label": f"跳过不可读取文件：{item.get('name', 'workspace file')}"})
        content = _report_markdown(prompt, context, search.get("hits", []), files)
        published = tool_executor(
            "publish_report",
            {"title": context.get("artifact_name", "agent-result.md"), "content": content},
        )
        trace.append({"step": "artifact_published", "label": "生成并登记 Markdown 结果文件"})
        return {
            "result": "本地 Agent 已完成任务。我检索了当前租户知识库、读取了工作区文件清单，并生成了可下载的 Markdown 报告。",
            "trace": trace,
            "artifact": published,
            "execution_mode": "local_demo",
        }

    system = (
        "你是智协 Agent，一个通过受控工具完成工作任务的企业智能体。"
        "你只能访问给定租户上下文中的资料。需要形成成果时必须调用 publish_report。"
        "不要声称执行了未调用的工具，不要猜测工具返回的事实。请用中文回答。\n\n"
        f"当前租户上下文：{json.dumps(context, ensure_ascii=False)}"
    )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]
    artifact: dict[str, Any] | None = None
    final = ""

    max_rounds = max(1, min(int(max_rounds), 12))
    reached_tool_limit = False
    for round_number in range(max_rounds):
        response = chat_completion(messages, tools=TOOL_SCHEMA, temperature=0.2)
        tool_calls = response.get("tool_calls") or []
        if not tool_calls:
            final = (response.get("content") or "任务执行完成。").strip()
            break

        assistant_calls = []
        for index, call in enumerate(tool_calls):
            call_id = call.get("id") or f"call_{round_number}_{index}"
            name = call.get("name", "")
            args = call.get("arguments") or {}
            if not isinstance(args, dict):
                args = {}
            assistant_calls.append(
                {
                    "id": call_id,
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
                }
            )
        messages.append({"role": "assistant", "content": response.get("content"), "tool_calls": assistant_calls})
        for call, assistant_call in zip(tool_calls, assistant_calls):
            name = call.get("name", "")
            args = call.get("arguments") or {}
            if not isinstance(args, dict):
                args = {}
            try:
                if name == "publish_report" and artifact is not None:
                    output = {"error": "本任务已经发布过报告，不能重复发布。"}
                else:
                    output = tool_executor(name, args)
                    if name == "publish_report":
                        artifact = output
                trace.append({"step": name, "label": f"调用工具：{name}"})
            except Exception as exc:  # Tool failures are returned to the model as bounded messages.
                output = {"error": str(exc)[:400]}
                trace.append({"step": "tool_error", "label": f"工具 {name} 执行失败"})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": assistant_call["id"],
                    "content": json.dumps(output, ensure_ascii=False),
                }
            )
        if round_number == max_rounds - 1:
            reached_tool_limit = True
    else:
        # Give the model one last turn to summarize the completed tool outputs,
        # with no tools attached so it cannot start another unfinished call.
        if reached_tool_limit:
            try:
                final_response = chat_completion(messages, temperature=0.2)
                final = (final_response.get("content") or "").strip()
            except Exception:
                final = "已达到工具调用轮数上限。请查看下方已发布的结果文件确认执行记录。"
        else:
            final = "Agent 已结束本轮任务。"

    if artifact is None:
        artifact = tool_executor(
            "publish_report",
            {"title": context.get("artifact_name", "agent-result.md"), "content": final or "任务执行完成。"},
        )
        trace.append({"step": "artifact_published", "label": "登记 Agent 结果文件"})
    trace.append({"step": "completed", "label": "Agent 任务完成"})
    return {
        "result": final or "任务执行完成。",
        "trace": trace,
        "artifact": artifact,
        "execution_mode": "model",
    }

