from __future__ import annotations

import base64
import json
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path
import httpx


@dataclass
class LlmRuntimeConfig:
    provider: str  # openai_compat | gemini | anthropic | ollama
    base_url: str
    api_key: str
    model_name: str
    temperature: float = 0.4
    max_tokens: int = 4096
    timeout_sec: float = 120.0
    proxy_url: str | None = None
    context_window: int = 64000
    max_concurrent_chunks: int = 3
    supports_multimodal: bool = False


def _client_kwargs(cfg: LlmRuntimeConfig) -> dict:
    kwargs: dict = {
        "timeout": httpx.Timeout(cfg.timeout_sec, connect=20.0),
    }
    if cfg.proxy_url:
        kwargs["proxy"] = cfg.proxy_url
    return kwargs


def _friendly_http_error(status: int, body: str, provider: str) -> RuntimeError:
    snippet = body[:300].strip()
    if status == 401:
        return RuntimeError(f"API Key 无效或已过期 (HTTP 401)。请检查设置页中的 {provider} 凭证。详情: {snippet}")
    if status == 403:
        return RuntimeError(f"无权访问该模型或区域受限 (HTTP 403)。请检查模型名称或配置代理。详情: {snippet}")
    if status == 404:
        return RuntimeError(f"端点或模型名称不存在 (HTTP 404)。请核对 Base URL 与 Model Name。详情: {snippet}")
    if status == 429:
        return RuntimeError(f"触发模型服务商限流或余额不足 (HTTP 429)。建议稍后重试或切换其他配置档案。详情: {snippet}")
    return RuntimeError(f"LLM 请求失败 (HTTP {status}): {snippet}")


async def _stream_openai_compat(
    cfg: LlmRuntimeConfig,
    messages: list[dict],
) -> AsyncGenerator[str, None]:
    url = cfg.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"

    payload = {
        "model": cfg.model_name,
        "messages": messages,
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
        "stream": True,
    }

    async with httpx.AsyncClient(**_client_kwargs(cfg)) as client:
        async with client.stream("POST", url, headers=headers, json=payload) as resp:
            if resp.status_code >= 400:
                body = (await resp.aread()).decode("utf-8", errors="ignore")
                raise _friendly_http_error(resp.status_code, body, cfg.provider)

            async for line in resp.aiter_lines():
                line = line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content") or ""
                    if text:
                        yield text
                except json.JSONDecodeError:
                    continue


async def _stream_gemini(
    cfg: LlmRuntimeConfig,
    messages: list[dict],
    *,
    image_paths: list[Path] | None = None,
) -> AsyncGenerator[str, None]:
    base = (cfg.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    url = f"{base}/models/{cfg.model_name}:streamGenerateContent"
    params = {"alt": "sse", "key": cfg.api_key}

    system_parts: list[dict] = []
    contents: list[dict] = []
    for msg in messages:
        role = msg.get("role", "user")
        content = str(msg.get("content", ""))
        if role == "system":
            system_parts.append({"text": content})
        else:
            gem_role = "model" if role == "assistant" else "user"
            parts: list[dict] = [{"text": content}]
            contents.append({"role": gem_role, "parts": parts})

    # Attach optional extracted keyframes to the last user message when multimodal enabled
    if image_paths and contents and cfg.supports_multimodal:
        for img_path in image_paths[:4]:
            if img_path.exists():
                b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
                contents[-1]["parts"].append(
                    {"inline_data": {"mime_type": "image/jpeg", "data": b64}}
                )

    payload: dict = {
        "contents": contents,
        "generationConfig": {
            "temperature": cfg.temperature,
            "maxOutputTokens": cfg.max_tokens,
        },
    }
    if system_parts:
        payload["system_instruction"] = {"parts": system_parts}

    async with httpx.AsyncClient(**_client_kwargs(cfg)) as client:
        async with client.stream("POST", url, params=params, json=payload) as resp:
            if resp.status_code >= 400:
                body = (await resp.aread()).decode("utf-8", errors="ignore")
                raise _friendly_http_error(resp.status_code, body, "Gemini")

            async for line in resp.aiter_lines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                try:
                    obj = json.loads(data_str)
                    for cand in obj.get("candidates") or []:
                        for part in (cand.get("content") or {}).get("parts") or []:
                            txt = part.get("text")
                            if txt:
                                yield txt
                except json.JSONDecodeError:
                    continue


async def _stream_anthropic(
    cfg: LlmRuntimeConfig,
    messages: list[dict],
) -> AsyncGenerator[str, None]:
    base = (cfg.base_url or "https://api.anthropic.com").rstrip("/")
    url = f"{base}/v1/messages" if not base.endswith("/v1") else f"{base}/messages"
    headers = {
        "x-api-key": cfg.api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }

    system_text = "\n\n".join(
        str(m["content"]) for m in messages if m.get("role") == "system"
    ).strip()
    anth_msgs = [
        {"role": m["role"], "content": str(m["content"])}
        for m in messages
        if m.get("role") in ("user", "assistant")
    ]

    payload: dict = {
        "model": cfg.model_name,
        "max_tokens": cfg.max_tokens,
        "temperature": cfg.temperature,
        "messages": anth_msgs,
        "stream": True,
    }
    if system_text:
        payload["system"] = system_text

    async with httpx.AsyncClient(**_client_kwargs(cfg)) as client:
        async with client.stream("POST", url, headers=headers, json=payload) as resp:
            if resp.status_code >= 400:
                body = (await resp.aread()).decode("utf-8", errors="ignore")
                raise _friendly_http_error(resp.status_code, body, "Anthropic Claude")

            async for line in resp.aiter_lines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if not data_str:
                    continue
                try:
                    ev = json.loads(data_str)
                    if ev.get("type") == "content_block_delta":
                        delta = ev.get("delta") or {}
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield delta["text"]
                except json.JSONDecodeError:
                    continue


async def _stream_ollama(
    cfg: LlmRuntimeConfig,
    messages: list[dict],
) -> AsyncGenerator[str, None]:
    base = (cfg.base_url or "http://127.0.0.1:11434").rstrip("/")
    if base.endswith("/v1"):
        async for chunk in _stream_openai_compat(cfg, messages):
            yield chunk
        return

    url = f"{base}/api/chat"
    payload = {
        "model": cfg.model_name,
        "messages": messages,
        "stream": True,
        "options": {
            "temperature": cfg.temperature,
            "num_predict": cfg.max_tokens,
        },
    }

    async with httpx.AsyncClient(**_client_kwargs(cfg)) as client:
        async with client.stream("POST", url, json=payload) as resp:
            if resp.status_code >= 400:
                body = (await resp.aread()).decode("utf-8", errors="ignore")
                raise _friendly_http_error(resp.status_code, body, "Ollama")

            async for line in resp.aiter_lines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    txt = (obj.get("message") or {}).get("content") or ""
                    if txt:
                        yield txt
                    if obj.get("done"):
                        break
                except json.JSONDecodeError:
                    continue


async def stream_chat_completion(
    cfg: LlmRuntimeConfig,
    messages: list[dict],
    *,
    image_paths: list[Path] | None = None,
) -> AsyncGenerator[str, None]:
    """Unified streaming router across OpenAI-compat, Gemini, Anthropic, and Ollama."""
    provider = (cfg.provider or "openai_compat").lower()
    if provider == "gemini":
        async for chunk in _stream_gemini(cfg, messages, image_paths=image_paths):
            yield chunk
    elif provider == "anthropic":
        async for chunk in _stream_anthropic(cfg, messages):
            yield chunk
    elif provider == "ollama":
        async for chunk in _stream_ollama(cfg, messages):
            yield chunk
    else:
        async for chunk in _stream_openai_compat(cfg, messages):
            yield chunk


async def complete_chat(cfg: LlmRuntimeConfig, messages: list[dict]) -> str:
    parts: list[str] = []
    async for chunk in stream_chat_completion(cfg, messages):
        parts.append(chunk)
    return "".join(parts)


async def test_llm_connection(cfg: LlmRuntimeConfig) -> dict:
    """Measure connectivity & TTFT (Time To First Token) for an LLM profile."""
    started = time.perf_counter()
    ttft_ms: int | None = None
    sample_chunks: list[str] = []

    test_cfg = LlmRuntimeConfig(
        provider=cfg.provider,
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        model_name=cfg.model_name,
        temperature=0.0,
        max_tokens=32,
        timeout_sec=min(cfg.timeout_sec, 30.0),
        proxy_url=cfg.proxy_url,
    )
    messages = [
        {"role": "user", "content": "Reply with OK only."}
    ]

    try:
        async for chunk in stream_chat_completion(test_cfg, messages):
            if ttft_ms is None:
                ttft_ms = int((time.perf_counter() - started) * 1000)
            sample_chunks.append(chunk)
            if len("".join(sample_chunks)) >= 16:
                break
        total_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": True,
            "ttft_ms": ttft_ms if ttft_ms is not None else total_ms,
            "total_ms": total_ms,
            "reply_preview": "".join(sample_chunks).strip()[:60],
            "message": "连接成功，模型响应正常",
        }
    except Exception as exc:
        return {
            "ok": False,
            "ttft_ms": None,
            "total_ms": int((time.perf_counter() - started) * 1000),
            "reply_preview": "",
            "message": str(exc),
        }
