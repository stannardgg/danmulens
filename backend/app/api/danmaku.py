from __future__ import annotations

import asyncio
import json
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import DanmakuRun, FilterPreset, Task
from app.schemas import DanmakuRunOut, RefilterRequest
from app.services.danmaku.ass_exporter import export_danmaku_to_ass
from app.services.danmaku.pipeline import run_danmaku_pipeline
from app.services.media.timeline_aligner import compute_density_and_highlights
from app.services.task_queue import add_task_log
from app.utils.files import get_task_dir

router = APIRouter(prefix="/tasks", tags=["danmaku"])


@router.get("/{task_id}/danmaku")
async def get_task_danmaku(
    task_id: str,
    view: str = Query(default="cleaned", pattern="^(cleaned|blocked|raw)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    q: str | None = None,
    category: str | None = None,
    sort_by: str = Query(default="time", pattern="^(time|repeat|score)$"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    tdir = get_task_dir(task_id)
    clean_file = tdir / "clean_danmaku.json"
    blocked_file = tdir / "blocked_samples.json"
    raw_file = tdir / "raw_danmaku.json"

    cleaned_all: list[dict] = (
        json.loads(clean_file.read_text(encoding="utf-8")) if clean_file.exists() else []
    )
    buckets, highlights = compute_density_and_highlights(cleaned_all, task.duration_sec)

    if view == "cleaned":
        source = list(cleaned_all)
        if sort_by == "repeat":
            source.sort(key=lambda x: (-int(x.get("repeat_count", 1)), float(x.get("time_sec", 0))))
        elif sort_by == "score":
            source.sort(key=lambda x: (-float(x.get("info_score", 0)), -int(x.get("repeat_count", 1))))
        else:
            source.sort(key=lambda x: float(x.get("time_sec", 0)))
    elif view == "blocked":
        source = json.loads(blocked_file.read_text(encoding="utf-8")) if blocked_file.exists() else []
        if category:
            source = [x for x in source if x.get("category") == category]
    else:
        source = json.loads(raw_file.read_text(encoding="utf-8")) if raw_file.exists() else []

    if q and q.strip():
        kw = q.strip().lower()
        source = [x for x in source if kw in str(x.get("text", "")).lower()]

    total = len(source)
    start = (page - 1) * page_size
    page_items = source[start : start + page_size]

    run_res = await db.execute(
        select(DanmakuRun).where(DanmakuRun.task_id == task_id).order_by(DanmakuRun.created_at.desc()).limit(1)
    )
    latest_run = run_res.scalar_one_or_none()

    return {
        "view": view,
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": page_items,
        "density_buckets": buckets,
        "highlights": highlights,
        "filter_stats": latest_run.filter_stats_json if latest_run else None,
        "preset_id": latest_run.preset_id if latest_run else None,
    }


@router.post("/{task_id}/danmaku/refilter", response_model=DanmakuRunOut)
async def refilter_task_danmaku(
    task_id: str,
    req: RefilterRequest,
    db: AsyncSession = Depends(get_db),
) -> DanmakuRunOut:
    """Offline millisecond re-filtering of immutable raw_danmaku.json without touching target site."""
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    tdir = get_task_dir(task_id)
    raw_file = tdir / "raw_danmaku.json"
    if not raw_file.exists():
        raise HTTPException(status_code=400, detail="当前任务没有原始弹幕缓存，无法重新清洗")

    raw_items = json.loads(raw_file.read_text(encoding="utf-8"))

    preset: FilterPreset | None = None
    if req.filter_preset_id:
        preset = await db.get(FilterPreset, req.filter_preset_id)
    if not preset:
        preset = await db.get(FilterPreset, "preset_standard")

    rules_cfg = dict(preset.rules_json if preset else {})
    if req.rules_override:
        rules_cfg.update(req.rules_override)

    # Support one-click "add to whitelist & refilter" from blocked sample drawer
    if req.add_whitelist_words:
        wl = list(rules_cfg.get("custom_whitelist_words") or [])
        for w in req.add_whitelist_words:
            cleaned_w = w.strip()
            if cleaned_w and cleaned_w not in wl:
                wl.append(cleaned_w)
        rules_cfg["custom_whitelist_words"] = wl
        if preset and not preset.is_builtin:
            preset.rules_json = rules_cfg

    pipe_out = await asyncio.to_thread(run_danmaku_pipeline, raw_items, rules_cfg)

    clean_file = tdir / "clean_danmaku.json"
    clean_file.write_text(json.dumps(pipe_out.cleaned, ensure_ascii=False), encoding="utf-8")

    blocked_file = tdir / "blocked_samples.json"
    blocked_file.write_text(json.dumps(pipe_out.blocked_samples, ensure_ascii=False), encoding="utf-8")

    ass_path: Path | None = None
    if req.generate_ass and pipe_out.cleaned:
        ass_path = export_danmaku_to_ass(pipe_out.cleaned, tdir / "danmaku.ass", title=task.title)

    dm_run = DanmakuRun(
        task_id=task.id,
        preset_id=preset.id if preset else None,
        raw_file_path=str(raw_file),
        cleaned_file_path=str(clean_file),
        blocked_file_path=str(blocked_file),
        ass_file_path=str(ass_path) if ass_path else None,
        raw_count=pipe_out.raw_count,
        cleaned_count=pipe_out.cleaned_count,
        folded_count=pipe_out.folded_count,
        filter_stats_json=pipe_out.stats,
    )
    db.add(dm_run)
    await db.commit()
    await db.refresh(dm_run)

    await add_task_log(
        db,
        task.id,
        "refilter",
        f"离线重洗完成（预设: {preset.name if preset else '自定义'}）：{pipe_out.raw_count} -> {pipe_out.cleaned_count} 条（压缩 {pipe_out.stats['reduction_ratio'] * 100:.1f}%）",
    )

    return DanmakuRunOut(
        id=dm_run.id,
        preset_id=dm_run.preset_id,
        raw_count=dm_run.raw_count,
        cleaned_count=dm_run.cleaned_count,
        folded_count=dm_run.folded_count,
        has_ass=bool(ass_path and ass_path.exists()),
        filter_stats=dm_run.filter_stats_json or {},
        created_at=dm_run.created_at,
    )
