from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response, StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db
from app.db.models import DanmakuRun, FilterPreset, MediaAsset, Summary, Task, TaskLog
from app.schemas import (
    BatchCreateTasksRequest,
    CreateTaskRequest,
    DanmakuRunOut,
    MediaAssetOut,
    SummaryOut,
    TaskDetailOut,
    TaskListItemOut,
    TaskLogOut,
)
from app.services.crawlers.registry import resolve_adapter
from app.services.danmaku.ass_exporter import export_danmaku_to_ass, export_danmaku_to_csv_bytes
from app.services.danmaku.pipeline import run_danmaku_pipeline
from app.services.event_bus import event_bus
from app.services.media.timeline_aligner import compute_density_and_highlights
from app.services.task_queue import task_queue
from app.utils.files import (
    get_task_dir,
    remove_task_directory,
    remove_task_media_only,
    sanitize_filename,
)
from app.utils.ssrf_guard import SSRFError

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _serialize_summary(s: Summary) -> SummaryOut:
    return SummaryOut(
        id=s.id,
        task_id=s.task_id,
        llm_profile_id=s.llm_profile_id,
        prompt_template_id=s.prompt_template_id,
        target_scope=s.target_scope,
        model_display_name=s.model_display_name,
        content_markdown=s.content_markdown,
        highlights=s.highlights_json or [],
        prompt_tokens=s.prompt_tokens,
        completion_tokens=s.completion_tokens,
        strategy=s.strategy,
        status=s.status,
        error_message=s.error_message,
        created_at=s.created_at,
    )


def _serialize_task_detail(task: Task) -> TaskDetailOut:
    media_out: MediaAssetOut | None = None
    if task.media_asset:
        m = task.media_asset
        media_out = MediaAssetOut(
            has_video=bool(m.video_path and Path(m.video_path).exists()),
            has_audio=bool(m.audio_path and Path(m.audio_path).exists()),
            has_subtitle=bool(m.subtitle_path and Path(m.subtitle_path).exists()),
            has_transcript=bool(m.transcript_path and Path(m.transcript_path).exists()),
            transcript_source=m.transcript_source,
            resolution=m.resolution,
            file_size_bytes=m.file_size_bytes,
            keyframes_count=len(m.keyframes_json or []),
        )

    dm_out: DanmakuRunOut | None = None
    if task.danmaku_runs:
        latest = task.danmaku_runs[0]
        dm_out = DanmakuRunOut(
            id=latest.id,
            preset_id=latest.preset_id,
            raw_count=latest.raw_count,
            cleaned_count=latest.cleaned_count,
            folded_count=latest.folded_count,
            has_ass=bool(latest.ass_file_path and Path(latest.ass_file_path).exists()),
            filter_stats=latest.filter_stats_json or {},
            created_at=latest.created_at,
        )

    return TaskDetailOut(
        id=task.id,
        source_url=task.source_url,
        platform=task.platform,
        video_uid=task.video_uid,
        title=task.title,
        author=task.author,
        cover_url=task.cover_url,
        duration_sec=task.duration_sec,
        crawl_mode=task.crawl_mode,
        status=task.status,
        stage_label=task.stage_label,
        progress=task.progress,
        options=task.options_json or {},
        error_message=task.error_message,
        created_at=task.created_at,
        updated_at=task.updated_at,
        media_asset=media_out,
        latest_danmaku_run=dm_out,
        summaries=[_serialize_summary(s) for s in task.summaries],
        logs=[
            TaskLogOut(
                id=lg.id,
                level=lg.level,
                stage=lg.stage,
                message=lg.message,
                advice=lg.advice,
                created_at=lg.created_at,
            )
            for lg in task.logs[-100:]
        ],
    )


@router.post("", response_model=TaskDetailOut, status_code=201)
async def create_task(req: CreateTaskRequest, db: AsyncSession = Depends(get_db)) -> TaskDetailOut:
    raw_url = req.url.strip()
    if raw_url.startswith("BV") and len(raw_url) == 12:
        raw_url = f"https://www.bilibili.com/video/{raw_url}"
    try:
        adapter = resolve_adapter(raw_url)
    except SSRFError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    task = Task(
        source_url=raw_url,
        platform=adapter.platform_name,
        title="排队解析中...",
        crawl_mode=req.crawl_mode,
        status="queued",
        stage_label="已入队，等待执行",
        progress=0,
        options_json={
            "part_index": req.part_index,
            "video_options": req.video_options.model_dump(),
            "danmaku_options": req.danmaku_options.model_dump(),
            "auto_summarize": req.auto_summarize.model_dump(),
        },
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    await task_queue.enqueue(task.id)

    loaded = await db.execute(
        select(Task)
        .where(Task.id == task.id)
        .options(
            selectinload(Task.media_asset),
            selectinload(Task.danmaku_runs),
            selectinload(Task.summaries),
            selectinload(Task.logs),
        )
    )
    return _serialize_task_detail(loaded.scalar_one())


@router.post("/batch", response_model=list[TaskDetailOut], status_code=201)
async def batch_create_tasks(req: BatchCreateTasksRequest, db: AsyncSession = Depends(get_db)) -> list[TaskDetailOut]:
    """Batch-enqueue multiple parts of a multi-P video / playlist."""
    raw_url = req.url.strip()
    if raw_url.startswith("BV") and len(raw_url) == 12:
        raw_url = f"https://www.bilibili.com/video/{raw_url}"
    try:
        adapter = resolve_adapter(raw_url)
    except SSRFError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    created_ids: list[str] = []
    for p_idx in req.part_indices:
        sep = "&" if "?" in raw_url else "?"
        part_url = f"{raw_url}{sep}p={p_idx}" if adapter.platform_name == "bilibili" and "p=" not in raw_url else raw_url
        task = Task(
            source_url=part_url,
            platform=adapter.platform_name,
            title=f"分 P{p_idx} 排队解析中...",
            crawl_mode=req.crawl_mode,
            status="queued",
            stage_label="已批量入队",
            progress=0,
            options_json={
                "part_index": p_idx,
                "video_options": req.video_options.model_dump(),
                "danmaku_options": req.danmaku_options.model_dump(),
                "auto_summarize": req.auto_summarize.model_dump(),
            },
        )
        db.add(task)
        await db.flush()
        created_ids.append(task.id)

    await db.commit()
    for tid in created_ids:
        await task_queue.enqueue(tid)

    loaded = await db.execute(
        select(Task)
        .where(Task.id.in_(created_ids))
        .options(
            selectinload(Task.media_asset),
            selectinload(Task.danmaku_runs),
            selectinload(Task.summaries),
            selectinload(Task.logs),
        )
    )
    return [_serialize_task_detail(t) for t in loaded.scalars().all()]


@router.post("/demo", response_model=TaskDetailOut, status_code=201)
async def create_demo_task(db: AsyncSession = Depends(get_db)) -> TaskDetailOut:
    """
    Create a realistic offline demonstration task showcasing 4-stage danmaku filtering,
    Z-score high-energy highlight peaks, transcript alignment, and sample Markdown synthesis.
    """
    task = Task(
        source_url="https://www.bilibili.com/video/BV1DanmuDemo01",
        platform="bilibili",
        video_uid="BV1DanmuDemo01",
        title="【演示任务】2026 新一代桌面端 GPU 功耗与散热深度实测拆解",
        author="极客硬件实验室",
        cover_url="",
        duration_sec=600,
        crawl_mode="both",
        status="completed",
        stage_label="演示数据就绪",
        progress=100,
        options_json={
            "video_options": {"quality": "1080p", "audio_only": False, "download_subtitles": True},
            "danmaku_options": {"filter_preset_id": "preset_standard", "generate_ass": True},
            "auto_summarize": {"enabled": False},
        },
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    tdir = get_task_dir(task.id)

    # Generate rich realistic raw danmaku (ads, check-ins, same-user flood, group bursts, fact-checks)
    raw_danmaku: list[dict] = []
    # Check-ins & ads at start
    for i in range(28):
        raw_danmaku.append({"time_sec": round(1.0 + i * 0.6, 2), "text": ["第一", "前排打卡", "热乎的", "已三连", "下次一定", "火钳刘明", "来了来了"][i % 7], "mode": 1, "color": "#FFFFFF", "user_hash": f"u_chk_{i}"})
    for i, ad in enumerate([
        "加v信 abc99881 领内部优惠券",
        "私聊领全套教程 扣扣群 88421099",
        "看我主页免费领课 躺赚日入500",
        "https://promo.example.com/deal 拼多多助力砍一刀",
    ]):
        raw_danmaku.append({"time_sec": round(15 + i * 90, 2), "text": ad, "mode": 1, "color": "#FFFFFF", "user_hash": f"u_ad_{i}"})
    # Same-user malicious flood
    for i in range(8):
        raw_danmaku.append({"time_sec": round(45.0 + i * 0.9, 2), "text": "某厂又充值了吧", "mode": 1, "color": "#FFFFFF", "user_hash": "flood_user_01"})
    # Gibberish & punctuation
    for i, junk in enumerate(["asdfghjklzxc", "qwertyuiopdfg", "？？？？？", "66666666", "111111"]):
        raw_danmaku.append({"time_sec": round(70 + i * 10, 2), "text": junk, "mode": 1, "color": "#FFFFFF", "user_hash": f"u_j_{i}"})
    # Meaningful comments throughout
    meaningful = [
        (32.5, "这次测试终于统一了机箱风道和硅脂型号，好评"),
        (85.2, "注意看测试平台用的驱动版本是 572.16，老版本帧率会低 6%"),
        (140.0, "待机功耗降到 11W 确实比上代强太多了"),
        (195.4, "这里满载温控曲线其实偏向静音，手动拉高 10% 转速还能降 5 度"),
        (268.0, "勘误：PPT 里显存带宽写成了 672GB/s，按 28Gbps 256bit 算应该是 896GB/s"),
        (345.0, "拆开背板才发现供电相数缩水了两相，难怪超频空间有限"),
        (415.0, "双烤 30 分钟后热点温度 86 度，对小机箱用户很友好"),
        (488.0, "这个价位如果只打 2K 游戏，其实买上代二手性价比更高"),
        (555.0, "课代表总结：能耗比提升 22%，噪音明显下降，但首发溢价偏高建议等 618"),
    ]
    for idx, (ts, txt) in enumerate(meaningful):
        raw_danmaku.append({"time_sec": ts, "text": txt, "mode": 1, "color": "#FFFFFF", "user_hash": f"u_val_{idx}"})
    # High-energy Peak #1 around 03:05 (185s) — benchmark shock + room temp fact-check
    for i in range(46):
        raw_danmaku.append({"time_sec": round(182.0 + (i % 12) * 0.9, 2), "text": "前方高能" if i < 24 else "注意看右上角室温变了！", "mode": 1, "color": "#FF6699", "user_hash": f"u_pk1_{i}"})
    # High-energy Peak #2 around 05:40 (340s) — teardown surprise
    for i in range(62):
        raw_danmaku.append({"time_sec": round(336.0 + (i % 13) * 0.85, 2), "text": "绷不住了散热片这么薄" if i < 38 else "这波拆机太真实了", "mode": 5 if i % 10 == 0 else 1, "color": "#FFD166", "user_hash": f"u_pk2_{i}"})
    # High-energy Peak #3 around 08:30 (510s) — price reveal
    for i in range(38):
        raw_danmaku.append({"time_sec": round(506.0 + (i % 11) * 0.9, 2), "text": "等等党永远胜利" if i < 22 else "首发价格劝退", "mode": 1, "color": "#38BDF8", "user_hash": f"u_pk3_{i}"})

    raw_file = tdir / "raw_danmaku.json"
    raw_file.write_text(json.dumps(raw_danmaku, ensure_ascii=False), encoding="utf-8")

    preset = await db.get(FilterPreset, "preset_standard")
    pipe_out = run_danmaku_pipeline(raw_danmaku, preset.rules_json if preset else {})

    clean_file = tdir / "clean_danmaku.json"
    clean_file.write_text(json.dumps(pipe_out.cleaned, ensure_ascii=False), encoding="utf-8")
    blocked_file = tdir / "blocked_samples.json"
    blocked_file.write_text(json.dumps(pipe_out.blocked_samples, ensure_ascii=False), encoding="utf-8")
    ass_path = export_danmaku_to_ass(pipe_out.cleaned, tdir / "danmaku.ass", title=task.title)

    transcript = [
        {"start_sec": 0.0, "end_sec": 45.0, "text": "大家好，今天我们对 2026 新款桌面级显卡进行全流程功耗、噪音和拆机实测，全程使用统一机箱风道。"},
        {"start_sec": 120.0, "end_sec": 198.0, "text": "在 4K 满载测试中，新款核心功耗比上代低了 18W，帧率提升约 14%，表现非常稳健。"},
        {"start_sec": 255.0, "end_sec": 300.0, "text": "规格方面采用 256bit 显存位宽与 28Gbps 显存颗粒，PPT 展示参数如画面所示。"},
        {"start_sec": 330.0, "end_sec": 370.0, "text": "接下来我们直接拆解散热模组，可以看到均热板与热管布局，供电部分相比旗舰版做了精简。"},
        {"start_sec": 495.0, "end_sec": 580.0, "text": "最后公布官方建议零售价与选购结论：能耗比和静音表现优秀，但首发价格偏高，追求性价比建议观望促销。"},
    ]
    tr_file = tdir / "transcript.json"
    tr_file.write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")

    _, highlights = compute_density_and_highlights(pipe_out.cleaned, task.duration_sec)

    db.add(
        MediaAsset(
            task_id=task.id,
            transcript_path=str(tr_file),
            transcript_source="platform_subtitle",
            resolution="1080p",
            file_size_bytes=0,
        )
    )
    db.add(
        DanmakuRun(
            task_id=task.id,
            preset_id="preset_standard",
            raw_file_path=str(raw_file),
            cleaned_file_path=str(clean_file),
            blocked_file_path=str(blocked_file),
            ass_file_path=str(ass_path),
            raw_count=pipe_out.raw_count,
            cleaned_count=pipe_out.cleaned_count,
            folded_count=pipe_out.folded_count,
            filter_stats_json=pipe_out.stats,
        )
    )
    db.add(
        Summary(
            task_id=task.id,
            target_scope="combined",
            model_display_name="示例报告（配置 LLM 后可实时重新生成与追问）",
            content_markdown=(
                "## 一句话核心结论\n"
                "本视频实测了 2026 新款桌面 GPU 的能耗比与散热拆解，**能效提升显著但散热与供电存在精简，首发价性价比一般**。\n\n"
                "## 结构化脉络与关键要点\n"
                "- **[00:00] 测试基准说明**：统一机箱风道与硅脂，采用 572.16 驱动版本。\n"
                "- **[03:00] 4K 满载功耗对比**：满载功耗较上代低 18W、帧率提升约 14%，待机功耗降至 11W。\n"
                "- **[05:30] 拆机与散热解析**：均热板和静音风扇曲线表现不错，但散热鳍片偏薄、供电相数缩减两相，限制了超频上限。\n"
                "- **[08:26] 定价与购买建议**：适合看重静音和小机箱温控的用户，性价比玩家建议等促销节点。\n\n"
                "## 高能时刻与观众真实反应\n"
                "- **[03:02] 实测功耗揭晓（热度高峰）**：弹幕密集出现“前方高能(x24)”与“注意看右上角室温变了！(x22)”，观众敏锐捕捉到测试环境变量。\n"
                "- **[05:36] 拆机暴露散热鳍片厚度（全片最高峰）**：弹幕集中刷屏“绷不住了散热片这么薄(x38)”和“这波拆机太真实了(x24)”。\n"
                "- **[08:26] 首发定价公布**：评论区与弹幕形成“等等党永远胜利(x22)”共识。\n\n"
                "## 观众勘误与补充信息（Fact-Check）\n"
                "- **[04:28] 参数勘误**：观众指出画面 PPT 将显存带宽误写为 `672GB/s`，按 `28Gbps × 256bit` 换算应为 `896GB/s`。\n"
                "- **[03:15] 调校补充**：观众反馈原厂风扇策略偏向静音，手动拉高 10% 转速可再降约 5℃。\n"
            ),
            highlights_json=highlights,
            prompt_tokens=680,
            completion_tokens=420,
            strategy="direct",
            status="completed",
        )
    )
    db.add(
        TaskLog(
            task_id=task.id,
            level="info",
            stage="demo",
            message=f"已生成离线演示任务：原始弹幕 {pipe_out.raw_count} 条 -> 清洗后 {pipe_out.cleaned_count} 条（压缩 {pipe_out.stats['reduction_ratio']*100:.1f}%）。",
        )
    )
    await db.commit()

    loaded = await db.execute(
        select(Task)
        .where(Task.id == task.id)
        .options(
            selectinload(Task.media_asset),
            selectinload(Task.danmaku_runs),
            selectinload(Task.summaries),
            selectinload(Task.logs),
        )
    )
    return _serialize_task_detail(loaded.scalar_one())


@router.get("")
async def list_tasks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    crawl_mode: str | None = None,
    status: str | None = None,
    platform: str | None = None,
    q: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = select(Task).options(
        selectinload(Task.media_asset),
        selectinload(Task.danmaku_runs),
        selectinload(Task.summaries),
    )
    count_stmt = select(func.count(Task.id))

    if crawl_mode:
        stmt = stmt.where(Task.crawl_mode == crawl_mode)
        count_stmt = count_stmt.where(Task.crawl_mode == crawl_mode)
    if status:
        stmt = stmt.where(Task.status == status)
        count_stmt = count_stmt.where(Task.status == status)
    if platform:
        stmt = stmt.where(Task.platform == platform)
        count_stmt = count_stmt.where(Task.platform == platform)
    if q and q.strip():
        like = f"%{q.strip()}%"
        cond = or_(Task.title.ilike(like), Task.author.ilike(like), Task.video_uid.ilike(like), Task.source_url.ilike(like))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = (await db.execute(count_stmt)).scalar() or 0
    rows = (
        await db.execute(
            stmt.order_by(Task.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars().all()

    items: list[TaskListItemOut] = []
    for t in rows:
        latest_dm = t.danmaku_runs[0] if t.danmaku_runs else None
        media = t.media_asset
        items.append(
            TaskListItemOut(
                id=t.id,
                source_url=t.source_url,
                platform=t.platform,
                video_uid=t.video_uid,
                title=t.title,
                author=t.author,
                cover_url=t.cover_url,
                duration_sec=t.duration_sec,
                crawl_mode=t.crawl_mode,
                status=t.status,
                stage_label=t.stage_label,
                progress=t.progress,
                error_message=t.error_message,
                raw_danmaku_count=latest_dm.raw_count if latest_dm else 0,
                cleaned_danmaku_count=latest_dm.cleaned_count if latest_dm else 0,
                summaries_count=len(t.summaries),
                media_size_bytes=media.file_size_bytes if media else 0,
                has_video_file=bool(media and media.video_path and Path(media.video_path).exists()),
                created_at=t.created_at,
                updated_at=t.updated_at,
            )
        )

    return {
        "items": [it.model_dump() for it in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{task_id}", response_model=TaskDetailOut)
async def get_task(task_id: str, db: AsyncSession = Depends(get_db)) -> TaskDetailOut:
    res = await db.execute(
        select(Task)
        .where(Task.id == task_id)
        .options(
            selectinload(Task.media_asset),
            selectinload(Task.danmaku_runs),
            selectinload(Task.summaries),
            selectinload(Task.logs),
        )
    )
    task = res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return _serialize_task_detail(task)


@router.get("/{task_id}/events")
async def stream_task_events(task_id: str, db: AsyncSession = Depends(get_db)) -> StreamingResponse:
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    async def _gen():
        # Emit current snapshot immediately so late joiners sync instantly
        snap = {
            "task_id": task.id,
            "status": task.status,
            "progress": task.progress,
            "stage_label": task.stage_label,
            "error_message": task.error_message,
            "title": task.title,
        }
        if task.status in ("completed", "failed", "cancelled"):
            ev_name = "done" if task.status == "completed" else ("error" if task.status == "failed" else "cancelled")
            yield f"event: {ev_name}\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
            return

        yield f"event: progress\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
        async for chunk in event_bus.subscribe(f"task:{task_id}"):
            yield chunk

    return StreamingResponse(_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{task_id}/cancel")
async def cancel_task(task_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    await task_queue.cancel_task(task_id)
    return {"ok": True, "task_id": task_id}


@router.post("/{task_id}/retry", response_model=TaskDetailOut)
async def retry_task(task_id: str, db: AsyncSession = Depends(get_db)) -> TaskDetailOut:
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    task.status = "queued"
    task.progress = 0
    task.stage_label = "已重新入队等待重试"
    task.error_message = None
    await db.commit()
    await task_queue.enqueue(task.id)
    return await get_task(task_id, db)


@router.delete("/{task_id}")
async def delete_task(
    task_id: str,
    keep_summary: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(Task).where(Task.id == task_id).options(selectinload(Task.media_asset))
    )
    task = res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    if keep_summary:
        freed = remove_task_media_only(task_id)
        if task.media_asset:
            task.media_asset.video_path = None
            task.media_asset.audio_path = None
            task.media_asset.file_size_bytes = 0
        await db.commit()
        return {"ok": True, "mode": "media_cleaned", "freed_bytes": freed}

    await task_queue.cancel_task(task_id)
    freed = remove_task_directory(task_id)
    await db.delete(task)
    await db.commit()
    return {"ok": True, "mode": "deleted", "freed_bytes": freed}


@router.get("/{task_id}/media/{kind}")
async def serve_task_media(task_id: str, kind: str, db: AsyncSession = Depends(get_db)) -> FileResponse:
    res = await db.execute(
        select(Task).where(Task.id == task_id).options(selectinload(Task.media_asset))
    )
    task = res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    tdir = get_task_dir(task_id)
    if kind == "cover":
        cover = tdir / "cover.jpg"
        if not cover.exists():
            raise HTTPException(status_code=404, detail="封面不存在")
        return FileResponse(cover, media_type="image/jpeg")

    if kind == "video":
        vpath = Path(task.media_asset.video_path) if (task.media_asset and task.media_asset.video_path) else (tdir / "video.mp4")
        if not vpath.exists():
            raise HTTPException(status_code=404, detail="视频文件不存在或已被清理")
        return FileResponse(vpath, media_type="video/mp4")

    if kind == "audio":
        apath = Path(task.media_asset.audio_path) if (task.media_asset and task.media_asset.audio_path) else (tdir / "audio.m4a")
        if not apath.exists():
            raise HTTPException(status_code=404, detail="音频文件不存在")
        return FileResponse(apath, media_type="audio/mp4")

    raise HTTPException(status_code=400, detail="不支持的媒体类型")


@router.get("/{task_id}/export")
async def export_task_artifact(
    task_id: str,
    format: str = Query(..., pattern="^(md|json|csv|ass|mp4)$"),
    summary_id: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Task)
        .where(Task.id == task_id)
        .options(
            selectinload(Task.media_asset),
            selectinload(Task.danmaku_runs),
            selectinload(Task.summaries),
        )
    )
    task = res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    safe_title = sanitize_filename(task.title, fallback=task.id)
    tdir = get_task_dir(task_id)

    def _disposition(ext: str) -> str:
        encoded = quote(f"{safe_title}.{ext}")
        return f"attachment; filename=\"danmulens_{task.id}.{ext}\"; filename*=UTF-8''{encoded}"

    if format == "mp4":
        vpath = Path(task.media_asset.video_path) if (task.media_asset and task.media_asset.video_path) else (tdir / "video.mp4")
        if not vpath.exists():
            raise HTTPException(status_code=404, detail="视频文件不存在或已清理")
        return FileResponse(vpath, media_type="video/mp4", headers={"Content-Disposition": _disposition("mp4")})

    if format == "ass":
        ass_file = tdir / "danmaku.ass"
        if not ass_file.exists():
            clean_file = tdir / "clean_danmaku.json"
            if not clean_file.exists():
                raise HTTPException(status_code=404, detail="暂无清洗弹幕可导出为 ASS")
            items = json.loads(clean_file.read_text(encoding="utf-8"))
            export_danmaku_to_ass(items, ass_file, title=task.title)
        return FileResponse(ass_file, media_type="text/plain; charset=utf-8", headers={"Content-Disposition": _disposition("ass")})

    if format == "csv":
        clean_file = tdir / "clean_danmaku.json"
        if not clean_file.exists():
            raise HTTPException(status_code=404, detail="暂无清洗弹幕数据")
        items = json.loads(clean_file.read_text(encoding="utf-8"))
        csv_bytes = export_danmaku_to_csv_bytes(items)
        return Response(content=csv_bytes, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": _disposition("csv")})

    if format == "json":
        clean_file = tdir / "clean_danmaku.json"
        cleaned = json.loads(clean_file.read_text(encoding="utf-8")) if clean_file.exists() else []
        latest_run = task.danmaku_runs[0] if task.danmaku_runs else None
        bundle = {
            "notice": "仅供个人学习与研究使用，请遵守原平台服务条款及创作者版权协议。",
            "task": {
                "id": task.id,
                "title": task.title,
                "author": task.author,
                "platform": task.platform,
                "source_url": task.source_url,
                "duration_sec": task.duration_sec,
            },
            "filter_stats": latest_run.filter_stats_json if latest_run else {},
            "cleaned_danmaku": cleaned,
            "summaries": [
                {
                    "id": s.id,
                    "scope": s.target_scope,
                    "model": s.model_display_name,
                    "content_markdown": s.content_markdown,
                }
                for s in task.summaries
            ],
        }
        return Response(
            content=json.dumps(bundle, ensure_ascii=False, indent=2).encode("utf-8"),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": _disposition("json")},
        )

    # format == "md"
    target_sum: Summary | None = None
    if summary_id:
        target_sum = next((s for s in task.summaries if s.id == summary_id), None)
    if not target_sum and task.summaries:
        target_sum = task.summaries[0]

    latest_run = task.danmaku_runs[0] if task.danmaku_runs else None
    lines = [
        f"# {task.title}",
        "",
        f"- **来源平台**：{task.platform}",
        f"- **作者 / 频道**：{task.author or '未知'}",
        f"- **原始链接**：{task.source_url}",
    ]
    if latest_run:
        ratio = (latest_run.filter_stats_json or {}).get("reduction_ratio", 0) * 100
        lines.append(f"- **弹幕清洗**：原始 {latest_run.raw_count} 条 → 清洗后 {latest_run.cleaned_count} 条（去噪压缩 {ratio:.1f}%）")
    lines.append("")
    lines.append("> 版权提示：本报告由 DanmuLens 生成，仅供个人学习、无障碍辅助与内容研究使用，请遵守原平台服务条款及创作者版权协议。")
    lines.append("")
    lines.append("---")
    lines.append("")
    if target_sum:
        lines.append(target_sum.content_markdown)
    else:
        lines.append("（尚未生成 AI 总结报告）")

    return Response(
        content="\n".join(lines).encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": _disposition("md")},
    )
