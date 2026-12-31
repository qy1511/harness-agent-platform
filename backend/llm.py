"""OpenAI-compatible chat completion provider.

Configure ``LLM_BASE_URL`` and ``LLM_MODEL`` to enable a real model. ``LLM_API_KEY``
is optional so local Ollama-compatible servers can be used without a credential.
The module intentionally uses only the Python standard library.
"""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit, urlunsplit


class ProviderError(RuntimeError):
    """A safe, user-facing provider error that never contains request secrets."""


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def provider_config() -> dict[str, Any]:
    """Return non-secret provider settings suitable for a status API response."""
    base_url = _env("LLM_BASE_URL").rstrip("/")
    model = _env("LLM_MODEL")
    api_key = _env("LLM_API_KEY")
    parsed = urlsplit(base_url)
    host = (parsed.hostname or "").lower()
    safe_base_url = urlunsplit((parsed.scheme, parsed.netloc.rsplit("@", 1)[-1], parsed.path, "", "")) if parsed.scheme else ""

    if "deepseek" in host:
        provider = "DeepSeek"
    elif host in {"localhost", "127.0.0.1", "::1"} and "11434" in (urlsplit(base_url).netloc or ""):
        provider = "Ollama-compatible"
    elif "openai.com" in host:
        provider = "OpenAI"
    elif host:
        provider = "OpenAI-compatible"
    else:
        provider = "未配置"

    return {
        "configured": bool(base_url and model),
        "base_url": safe_base_url,
        "model": model,
        "provider": provider,
        "api_key_configured": bool(api_key),
    }


def _completion_url(base_url: str) -> str:
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ProviderError("模型服务地址无效，请在 .env 中配置 HTTP 或 HTTPS 地址。")
    path = parsed.path.rstrip("/")
    if path.endswith("/chat/completions"):
        final_path = path
    else:
        final_path = f"{path}/chat/completions" if path else "/chat/completions"
    return parsed._replace(path=final_path, query="", fragment="").geturl()


def _safe_http_error(exc: urllib.error.HTTPError) -> ProviderError:
    # Do not include provider response bodies. They can echo prompts or credentials.
    code = getattr(exc, "code", "unknown")
    if code in {401, 403}:
        return ProviderError(f"模型服务鉴权失败（HTTP {code}），请检查 LLM_API_KEY。")
    if code == 404:
        return ProviderError("模型接口或模型名称不存在（HTTP 404），请检查 LLM_BASE_URL 和 LLM_MODEL。")
    if code == 429:
        return ProviderError("模型服务当前限流（HTTP 429），请稍后重试或检查账户额度。")
    if code == 400:
        return ProviderError("模型服务拒绝了请求（HTTP 400），请检查模型名称和工具调用兼容性。")
    return ProviderError(f"模型服务请求失败（HTTP {code}）。")


def chat_completion(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    temperature: float = 0.2,
) -> dict[str, Any]:
    """Call a Chat Completions endpoint and normalize its assistant message.

    The normalized return value is ``{content, tool_calls, finish_reason}``. Each
    tool call has ``id``, ``name`` and a parsed ``arguments`` dictionary.
    """
    config = provider_config()
    if not config["configured"]:
        raise ProviderError(
            "尚未配置真实模型。请复制 .env.example 为 .env，并填写 LLM_BASE_URL、LLM_MODEL；"
            "云端服务再填写 LLM_API_KEY。"
        )

    payload: dict[str, Any] = {
        "model": config["model"],
        "messages": messages,
        "temperature": max(0.0, min(float(temperature), 2.0)),
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    api_key = _env("LLM_API_KEY")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    request = urllib.request.Request(
        _completion_url(config["base_url"]),
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        try:
            timeout = float(_env("LLM_TIMEOUT_SECONDS") or "90")
        except ValueError:
            raise ProviderError("LLM_TIMEOUT_SECONDS 必须是数字。") from None
        with urllib.request.urlopen(request, timeout=max(1.0, min(timeout, 300.0))) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise _safe_http_error(exc) from None
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise ProviderError("连接模型服务超时，请检查服务状态或调整 LLM_TIMEOUT_SECONDS。") from None
        raise ProviderError("无法连接模型服务，请检查 LLM_BASE_URL 和服务状态。") from None
    except (socket.timeout, TimeoutError):
        raise ProviderError("连接模型服务超时，请检查服务状态或调整 LLM_TIMEOUT_SECONDS。") from None
    except OSError:
        raise ProviderError("模型服务连接失败，请检查服务状态和网络。") from None

    try:
        decoded = json.loads(body.decode("utf-8"))
        choice = decoded["choices"][0]
        assistant = choice["message"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, IndexError, TypeError):
        raise ProviderError("模型服务返回了无法识别的响应格式。") from None
    if not isinstance(choice, dict) or not isinstance(assistant, dict):
        raise ProviderError("模型服务返回了无法识别的响应格式。")

    normalized_calls: list[dict[str, Any]] = []
    raw_calls = assistant.get("tool_calls") or []
    if not isinstance(raw_calls, list):
        raise ProviderError("模型服务返回了无法识别的工具调用格式。")
    for index, call in enumerate(raw_calls):
        if not isinstance(call, dict):
            raise ProviderError("模型服务返回了无法识别的工具调用格式。")
        function = call.get("function") or {}
        if not isinstance(function, dict):
            raise ProviderError("模型服务返回了无法识别的工具调用格式。")
        arguments = function.get("arguments", {})
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except json.JSONDecodeError:
                raise ProviderError("模型生成了无法解析的工具参数，请重试。") from None
        if not isinstance(arguments, dict):
            raise ProviderError("模型生成的工具参数必须是 JSON 对象。")
        normalized_calls.append(
            {
                "id": str(call.get("id") or f"tool-call-{index + 1}"),
                "name": str(function.get("name") or ""),
                "arguments": arguments,
            }
        )

    return {
        "content": assistant.get("content"),
        "tool_calls": normalized_calls,
        "finish_reason": str(choice.get("finish_reason") or "stop"),
    }

