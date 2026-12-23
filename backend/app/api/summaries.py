from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db, get_session_factory
from app.db.models import ChatMessage, LlmProfile, PromptTemplate, Summary, Task
from app.schemas import ChatRequest, CreateSummaryRequest, EstimateSummaryRequest, SummaryOut
from app.services.event_bus import event_bus
from app.services.llm.map_reduce import build_summary_plan, stream_followup_chat
from app.services.media.timeline_aligner import (
    build_aligned_timeline_blocks,
    compute_density_and_highlights,
)
from app.services.task_queue import (
    build_llm_runtime_config,
    cancel_summary_stream,
    start_summary_background,
)
from app.utils.files import get_task_dir

router = APIRouter(tags=["summaries"])


async def _resolve_profile(db: AsyncSession, profile_id: str | None) -> LlmProfile:
    profile: LlmProfile | None = None
    if profile_id and profile_id != "default":
        profile = await db.get(LlmProfile, profile_id)
    if not profile:
        res = await db.execute(
            select(LlmProfile).order_by(LlmProfile.is_default.desc(), LlmProfile.created_at.asc())
        )
        profile = res.scalars().first()
    if not profile:
        raise HTTPException(
            status_code=400,
            detail="尚未配置 LLM 模型档案。请点击右上角「配置模型」粘贴 API Key 或选择本地 Ollama 后重试。",
        )
    return profile


def _load_task_materials(task_id: str) -> tuple[list[dict], list[dict]]:
    tdir = get_task_dir(task_id)
    tr_file = tdir / "transcript.json"
    dm_file = tdir / "clean_danmaku.json"
    transcript = json.loads(tr_file.read_text(encoding="utf-8")) if tr_file.exists() else []
    danmaku = json.loads(dm_file.read_text(encoding="utf-8")) if dm_file.exists() else []
    return transcript, danmaku


@router.post("/tasks/{task_id}/summaries/estimate")
async def estimate_summary_tokens(
    task_id: str,
    req: EstimateSummaryRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    profile: LlmProfile | None = None
    if req.llm_profile_id and req.llm_profile_id != "default":
        profile = await db.get(LlmProfile, req.llm_profile_id)
    if not profile:
        res = await db.execute(
            select(LlmProfile).order_by(LlmProfile.is_default.desc(), LlmProfile.created_at.asc())
        )
        profile = res.scalars().first()

    template = await db.get(PromptTemplate, req.prompt_template_id) or await db.get(PromptTemplate, "tpl_general")
    transcript, danmaku = _load_task_materials(task_id)
    _, highlights = compute_density_and_highlights(danmaku, task.duration_sec)

    ctx_window = profile.context_window if profile else 64000
    plan = build_summary_plan(
        video_title=task.title,
        author=task.author,
        duration_sec=task.duration_sec,
        scope=req.scope,
        transcript_segments=transcript,
        cleaned_danmaku=danmaku,
        highlights=highlights,
        system_prompt=template.system_prompt if template else "",
        user_prompt_template=template.user_prompt_template if template else "{{danmaku_timeline}}",
        context_window=ctx_window,
    )

    return {
        "estimated_prompt_tokens": plan.estimated_prompt_tokens,
        "safe_budget_tokens": plan.safe_budget_tokens,
        "strategy": plan.strategy,
        "chunk_count": plan.chunk_count,
        "has_transcript": len(transcript) > 0,
        "has_danmaku": len(danmaku) > 0,
        "has_llm_profile": profile is not None,
    }


@router.post("/tasks/{task_id}/summaries", response_model=SummaryOut, status_code=201)
async def create_summary(
    task_id: str,
    req: CreateSummaryRequest,
    db: AsyncSession = Depends(get_db),
) -> SummaryOut:
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    profile = await _resolve_profile(db, req.llm_profile_id)
    template = await db.get(PromptTemplate, req.prompt_template_id) or await db.get(PromptTemplate, "tpl_general")

    summary = Summary(
        task_id=task.id,
        llm_profile_id=profile.id,
        prompt_template_id=template.id if template else None,
        target_scope=req.scope,
        model_display_name=f"{profile.name} ({profile.model_name})",
        status="streaming",
    )
    db.add(summary)
    await db.commit()
    await db.refresh(summary)

    await start_summary_background(summary.id)

    return SummaryOut(
        id=summary.id,
        task_id=summary.task_id,
        llm_profile_id=summary.llm_profile_id,
        prompt_template_id=summary.prompt_template_id,
        target_scope=summary.target_scope,
        model_display_name=summary.model_display_name,
        content_markdown=summary.content_markdown,
        highlights=summary.highlights_json or [],
        prompt_tokens=summary.prompt_tokens,
        completion_tokens=summary.completion_tokens,
        strategy=summary.strategy,
        status=summary.status,
        error_message=summary.error_message,
        created_at=summary.created_at,
    )


@router.get("/summaries/{summary_id}/stream")
async def stream_summary(summary_id: str, db: AsyncSession = Depends(get_db)) -> StreamingResponse:
    summary = await db.get(Summary, summary_id)
    if not summary:
        raise HTTPException(status_code=404, detail="总结记录不存在")

    async def _gen():
        if summary.status == "completed":
            if summary.content_markdown:
                yield f"event: token\ndata: {json.dumps({'delta': summary.content_markdown}, ensure_ascii=False)}\n\n"
            yield f"event: done\ndata: {json.dumps({'summary_id': summary.id, 'status': 'completed', 'highlights': summary.highlights_json or []}, ensure_ascii=False)}\n\n"
            return
        if summary.status == "failed":
            yield f"event: error\ndata: {json.dumps({'error': summary.error_message or '总结失败'}, ensure_ascii=False)}\n\n"
            return
        if summary.status == "cancelled":
            yield f"event: cancelled\ndata: {json.dumps({'summary_id': summary.id, 'content_markdown': summary.content_markdown}, ensure_ascii=False)}\n\n"
            return

        async for chunk in event_bus.subscribe(f"summary:{summary_id}"):
            yield chunk

    return StreamingResponse(_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/summaries/{summary_id}/cancel")
async def cancel_summary(summary_id: str) -> dict:
    stopped = cancel_summary_stream(summary_id)
    return {"ok": True, "stopped": stopped}


@router.get("/summaries/{summary_id}/messages")
async def list_chat_messages(summary_id: str, db: AsyncSession = Depends(get_db)) -> list[dict]:
    summary = await db.get(Summary, summary_id)
    if not summary:
        raise HTTPException(status_code=404, detail="总结记录不存在")
    res = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.summary_id == summary_id)
        .order_by(ChatMessage.created_at.asc())
    )
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "created_at": m.created_at.isoformat(),
        }
        for m in res.scalars().all()
    ]


@router.post("/summaries/{summary_id}/chat")
async def chat_with_summary(
    summary_id: str,
    req: ChatRequest,
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    summary = await db.get(Summary, summary_id)
    if not summary:
        raise HTTPException(status_code=404, detail="总结记录不存在")
    task = await db.get(Task, summary.task_id)
    if not task:
        raise HTTPException(status_code=404, detail="关联任务不存在")

    profile = await _resolve_profile(db, req.llm_profile_id or summary.llm_profile_id)
    cfg = build_llm_runtime_config(profile)

    # Load existing chat history
    hist_res = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.summary_id == summary_id)
        .order_by(ChatMessage.created_at.asc())
    )
    history = [{"role": m.role, "content": m.content} for m in hist_res.scalars().all()]

    # Persist user message immediately
    user_msg = ChatMessage(summary_id=summary_id, role="user", content=req.question.strip())
    db.add(user_msg)
    await db.commit()

    transcript, danmaku = _load_task_materials(task.id)
    blocks = build_aligned_timeline_blocks(transcript, danmaku, task.duration_sec, scope="combined")
    timeline_ctx = "\n\n".join(b["text"] for b in blocks)

    async def _gen():
        chunks: list[str] = []
        try:
            async for delta in stream_followup_chat(
                cfg,
                video_title=task.title,
                summary_markdown=summary.content_markdown,
                timeline_context=timeline_ctx,
                history=history,
                question=req.question.strip(),
            ):
                chunks.append(delta)
                yield f"event: token\ndata: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"

            full_reply = "".join(chunks)
            factory = get_session_factory()
            async with factory() as save_session:
                assistant_msg = ChatMessage(summary_id=summary_id, role="assistant", content=full_reply)
                save_session.add(assistant_msg)
                await save_session.commit()
                await save_session.refresh(assistant_msg)
                yield f"event: done\ndata: {json.dumps({'message_id': assistant_msg.id}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'error': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
