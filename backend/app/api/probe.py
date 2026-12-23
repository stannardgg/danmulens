from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import Task
from app.db.seed import get_setting_group
from app.schemas import DuplicateTaskHint, PagePartOut, ProbeRequest, ProbeResponse
from app.services.crawlers.registry import resolve_adapter
from app.utils.crypto import get_crypto
from app.utils.ssrf_guard import SSRFError

router = APIRouter(tags=["probe"])


@router.post("/probe", response_model=ProbeResponse)
async def probe_url(req: ProbeRequest, db: AsyncSession = Depends(get_db)) -> ProbeResponse:
    try:
        adapter = resolve_adapter(req.url)
    except SSRFError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cred_settings = await get_setting_group(db, "credentials")
    cookie = get_crypto().decrypt(cred_settings.get(f"{adapter.platform_name}_cookie_encrypted", ""))

    try:
        res = await adapter.probe(req.url, cookie=cookie)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"链接解析失败：{exc}。请确认链接可访问、网络连通，或尝试在设置中补充平台 Cookie。",
        ) from exc

    # Check local cache for an already-completed task with same platform + video_uid
    dup_hint: DuplicateTaskHint | None = None
    if res.video_uid:
        dup_q = await db.execute(
            select(Task)
            .where(
                Task.platform == res.platform,
                Task.video_uid == res.video_uid,
                Task.status == "completed",
            )
            .order_by(Task.created_at.desc())
            .limit(1)
        )
        dup_task = dup_q.scalar_one_or_none()
        if dup_task:
            dup_hint = DuplicateTaskHint(
                task_id=dup_task.id,
                crawl_mode=dup_task.crawl_mode,
                status=dup_task.status,
                created_at=dup_task.created_at,
            )

    return ProbeResponse(
        platform=res.platform,
        video_uid=res.video_uid,
        source_url=res.source_url,
        title=res.title,
        author=res.author,
        cover_url=res.cover_url,
        duration_sec=res.duration_sec,
        supports_danmaku=res.supports_danmaku,
        estimated_danmaku_count=res.estimated_danmaku_count,
        available_qualities=res.available_qualities,
        available_subtitles=res.available_subtitles,
        parts=[PagePartOut(**p.__dict__) for p in res.parts],
        duplicate_task=dup_hint,
    )
