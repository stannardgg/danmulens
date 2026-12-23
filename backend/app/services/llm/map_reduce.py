from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path

from app.services.llm.prompts import SCOPE_LABELS, render_prompt_template
from app.services.llm.router import LlmRuntimeConfig, complete_chat, stream_chat_completion
from app.services.media.timeline_aligner import (
    build_aligned_timeline_blocks,
    format_highlights_for_prompt,
    format_mmss,
)
from app.utils.tokenizer import estimate_tokens


@dataclass
class SummaryPlan:
    strategy: str  # direct | map_reduce
    estimated_prompt_tokens: int
    safe_budget_tokens: int
    chunk_count: int
    system_prompt: str
    direct_user_prompt: str
    chunks: list[str]
    highlights_text: str


def build_summary_plan(
    *,
    video_title: str,
    author: str,
    duration_sec: int,
    scope: str,
    transcript_segments: list[dict],
    cleaned_danmaku: list[dict],
    highlights: list[dict],
    system_prompt: str,
    user_prompt_template: str,
    context_window: int,
) -> SummaryPlan:
    """
    Build the prompt payload and decide Direct vs Time-Segmented Map-Reduce
    using the safe context threshold (context_window * 0.7).
    """
    blocks = build_aligned_timeline_blocks(
        transcript_segments,
        cleaned_danmaku,
        duration_sec,
        scope=scope,
    )
    timeline_full = "\n\n".join(b["text"] for b in blocks)
    if not timeline_full:
        timeline_full = "（当前任务未包含对应的转录或弹幕文本，请基于视频基础元数据给出说明与建议。）"

    transcript_text = ""
    if scope in ("video", "combined") and transcript_segments:
        # Keep concise formatted transcript lines when direct mode fits
        transcript_text = "\n".join(
            f"[{format_mmss(float(s.get('start_sec', 0)))}] {s.get('text', '')}"
            for s in transcript_segments
        )
    if not transcript_text:
        transcript_text = "（无额外字幕/转写补充，请主要参考上方时间轴上下文）"

    highlights_text = format_highlights_for_prompt(highlights)
    variables = {
        "video_title": video_title or "未命名视频",
        "author": author or "未知作者",
        "duration_display": format_mmss(duration_sec) if duration_sec else "未知时长",
        "scope_label": SCOPE_LABELS.get(scope, scope),
        "highlight_moments": highlights_text,
        "danmaku_timeline": timeline_full,
        # Avoid double-counting huge transcripts when already embedded in timeline blocks
        "transcript": transcript_text if len(transcript_text) < 8000 else "（完整转录已按时间段对齐至上方时间轴上下文中）",
    }

    direct_user = render_prompt_template(user_prompt_template, variables)
    total_tokens = estimate_tokens(system_prompt) + estimate_tokens(direct_user)
    safe_budget = max(4000, int(context_window * 0.7))

    if total_tokens <= safe_budget or len(blocks) <= 2:
        return SummaryPlan(
            strategy="direct",
            estimated_prompt_tokens=total_tokens,
            safe_budget_tokens=safe_budget,
            chunk_count=1,
            system_prompt=system_prompt,
            direct_user_prompt=direct_user,
            chunks=[],
            highlights_text=highlights_text,
        )

    # Time-segmented chunking with 1-block (~20-30s) overlap for context continuity
    chunk_token_limit = max(2500, int(safe_budget * 0.45))
    chunks: list[str] = []
    current_blocks: list[dict] = []
    current_tokens = 0

    for block in blocks:
        btok = estimate_tokens(block["text"])
        if current_blocks and (current_tokens + btok) > chunk_token_limit:
            chunks.append("\n\n".join(b["text"] for b in current_blocks))
            # Retain last block as ~30s overlap
            overlap = current_blocks[-1:]
            current_blocks = overlap + [block]
            current_tokens = sum(estimate_tokens(b["text"]) for b in current_blocks)
        else:
            current_blocks.append(block)
            current_tokens += btok

    if current_blocks:
        chunks.append("\n\n".join(b["text"] for b in current_blocks))

    return SummaryPlan(
        strategy="map_reduce",
        estimated_prompt_tokens=total_tokens,
        safe_budget_tokens=safe_budget,
        chunk_count=len(chunks),
        system_prompt=system_prompt,
        direct_user_prompt=direct_user,
        chunks=chunks,
        highlights_text=highlights_text,
    )


async def execute_summary_stream(
    cfg: LlmRuntimeConfig,
    plan: SummaryPlan,
    *,
    video_title: str,
    author: str,
    duration_sec: int,
    scope: str,
    user_prompt_template: str,
    image_paths: list[Path] | None = None,
    cancel_event: asyncio.Event | None = None,
) -> AsyncGenerator[tuple[str, str], None]:
    """
    Yields tuples of (event_type, payload):
      - ("status", "progress message")
      - ("token", "markdown delta")
    Handles both Direct streaming and concurrent Map-Reduce streaming seamlessly.
    """
    if plan.strategy == "direct":
        yield ("status", "正在生成 AI 智能总结...")
        messages = [
            {"role": "system", "content": plan.system_prompt},
            {"role": "user", "content": plan.direct_user_prompt},
        ]
        async for delta in stream_chat_completion(cfg, messages, image_paths=image_paths):
            if cancel_event and cancel_event.is_set():
                break
            yield ("token", delta)
        return

    # Map-Reduce strategy for extra-long videos
    yield ("status", f"视频上下文较长，启动 Map-Reduce 分段总结（共 {plan.chunk_count} 个时间分片）...")
    sem = asyncio.Semaphore(max(1, cfg.max_concurrent_chunks))

    async def _map_chunk(idx: int, chunk_text: str) -> str:
        async with sem:
            if cancel_event and cancel_event.is_set():
                return ""
            map_messages = [
                {
                    "role": "system",
                    "content": "你是视频内容分段提炼助手。请提炼该时间片段的核心要点、关键数据、高能弹幕反应以及观众指出的勘误或补充，保留 [MM:SS] 时间戳，简洁精炼。",
                },
                {
                    "role": "user",
                    "content": f"视频《{video_title}》第 {idx + 1}/{plan.chunk_count} 分段内容：\n\n{chunk_text}",
                },
            ]
            partial = await complete_chat(cfg, map_messages)
            return f"### 分段 {idx + 1}/{plan.chunk_count} 局部提炼\n{partial.strip()}"

    tasks = [asyncio.create_task(_map_chunk(i, ch)) for i, ch in enumerate(plan.chunks)]
    partials = await asyncio.gather(*tasks)
    if cancel_event and cancel_event.is_set():
        return

    yield ("status", "分段提炼完成，正在执行 Reduce 全局汇总与去重...")
    merged_partials = "\n\n".join(p for p in partials if p)
    reduce_user = render_prompt_template(
        user_prompt_template,
        {
            "video_title": video_title or "未命名视频",
            "author": author or "未知作者",
            "duration_display": format_mmss(duration_sec) if duration_sec else "未知时长",
            "scope_label": SCOPE_LABELS.get(scope, scope),
            "highlight_moments": plan.highlights_text,
            "danmaku_timeline": merged_partials,
            "transcript": "（长视频已通过 Map 阶段分段汇总，请基于上方各分段局部提炼合成统一全局报告）",
        },
    )
    reduce_messages = [
        {"role": "system", "content": plan.system_prompt},
        {"role": "user", "content": reduce_user},
    ]
    async for delta in stream_chat_completion(cfg, reduce_messages, image_paths=image_paths):
        if cancel_event and cancel_event.is_set():
            break
        yield ("token", delta)


async def stream_followup_chat(
    cfg: LlmRuntimeConfig,
    *,
    video_title: str,
    summary_markdown: str,
    timeline_context: str,
    history: list[dict],
    question: str,
) -> AsyncGenerator[str, None]:
    """Multi-turn interactive Q&A grounded in the task's transcript, cleaned danmaku, and generated summary."""
    # Trim context conservatively to leave room for history + answer
    max_ctx_chars = max(6000, int(cfg.context_window * 0.45 * 1.4))
    trimmed_ctx = timeline_context[:max_ctx_chars]

    system_msg = (
        f"你是 DanmuLens 交互式视频分析助手。用户正在针对视频《{video_title}》追问细节。"
        "请严格依据提供的总结报告、视频转录与清洗后弹幕回答，引用具体片段时尽量标注 [MM:SS] 时间戳。"
        "如果数据中未提及，请坦诚告知。"
    )
    context_msg = (
        f"【已生成的总结报告】\n{summary_markdown[:6000]}\n\n"
        f"【视频转录与清洗弹幕参考】\n{trimmed_ctx}"
    )

    messages: list[dict] = [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": f"以下是本视频的分析上下文资料：\n{context_msg}"},
        {"role": "assistant", "content": "已读取本视频的总结、转录稿与清洗后弹幕上下文，请问你想进一步了解什么？"},
    ]
    for msg in history[-12:]:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": question})

    async for delta in stream_chat_completion(cfg, messages):
        yield delta
