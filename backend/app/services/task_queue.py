from __future__ import annotations

import asyncio
import json
from pathlib import Path
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session_factory
from app.db.models import (
    DanmakuRun,
    FilterPreset,
    LlmProfile,
    MediaAsset,
    PromptTemplate,
    Summary,
    Task,
    TaskLog,
)
from app.db.seed import get_setting_group
from app.services.crawlers.base import DEFAULT_USER_AGENT, ProbeResult
from app.services.crawlers.registry import resolve_adapter
from app.services.danmaku.ass_exporter import export_danmaku_to_ass
from app.services.danmaku.pipeline import run_danmaku_pipeline
from app.services.event_bus import event_bus
from app.services.llm.map_reduce import build_summary_plan, execute_summary_stream
from app.services.llm.router import LlmRuntimeConfig
from app.services.media.asr_engine import extract_video_transcript
from app.services.media.ffmpeg_utils import extract_keyframes
from app.services.media.timeline_aligner import compute_density_and_highlights
from app.utils.crypto import get_crypto
from app.utils.files import get_task_dir
from app.utils.tokenizer import estimate_tokens


def _advise_for_error(exc: Exception) -> str:
    msg = str(exc).lower()
    if "401" in msg or "api key" in msg:
        return "请前往「LLM 与设置」检查 API Key 是否填写正确或已过期。"
    if "429" in msg or "rate" in msg or "限流" in msg:
        return "目标服务触发限流，请稍候片刻重试或降低系统并发任务数。"
    if "ffmpeg" in msg:
        return "请确认本机已安装 FFmpeg（macOS 可执行 brew install ffmpeg），或切换为 Docker 部署。"
    if "timeout" in msg or "connect" in msg or "dns" in msg:
        return "网络连接超时，请检查本机网络、代理设置或稍后重试。"
    if "cookie" in msg or "登录" in msg or "大会员" in msg or "412" in msg:
        return "目标平台可能触发风控或需要登录凭证，建议在「设置 -> 站点凭证」中粘贴 Cookie 后重试。"
    return "可展开下方诊断日志排查详情，修复后点击「断点重试」重新执行。"


async def add_task_log(
    session: AsyncSession,
    task_id: str,
    stage: str,
    message: str,
    *,
    level: str = "info",
    advice: str | None = None,
) -> None:
    log = TaskLog(
        task_id=task_id,
        level=level,
        stage=stage,
        message=message,
        advice=advice,
    )
    session.add(log)
    await session.commit()
    event_bus.publish(
        f"task:{task_id}",
        "log",
        {
            "level": level,
            "stage": stage,
            "message": message,
            "advice": advice,
        },
    )


async def _update_task_state(
    session: AsyncSession,
    task: Task,
    *,
    status: str | None = None,
    progress: int | None = None,
    stage_label: str | None = None,
    error_message: str | None = None,
) -> None:
    if status is not None:
        task.status = status
    if progress is not None:
        task.progress = max(0, min(100, progress))
    if stage_label is not None:
        task.stage_label = stage_label
    if error_message is not None:
        task.error_message = error_message
    await session.commit()

    ev_type = "progress"
    if task.status == "completed":
        ev_type = "done"
    elif task.status == "failed":
        ev_type = "error"
    elif task.status == "cancelled":
        ev_type = "cancelled"

    event_bus.publish(
        f"task:{task.id}",
        ev_type,
        {
            "task_id": task.id,
            "status": task.status,
            "progress": task.progress,
            "stage_label": task.stage_label,
            "error_message": task.error_message,
            "title": task.title,
        },
    )


async def _download_cover_cache(cover_url: str, dest: Path, platform: str) -> bool:
    if not cover_url or not cover_url.startswith(("http://", "https://")):
        return False
    headers = {"User-Agent": DEFAULT_USER_AGENT}
    if platform == "bilibili":
        headers["Referer"] = "https://www.bilibili.com/"
    try:
        async with httpx.AsyncClient(headers=headers, timeout=12.0, follow_redirects=True) as client:
            resp = await client.get(cover_url)
            if resp.status_code == 200 and len(resp.content) > 256:
                dest.write_bytes(resp.content)
                return True
    except Exception:
        return False
    return False


def build_llm_runtime_config(profile: LlmProfile) -> LlmRuntimeConfig:
    params = profile.default_params_json or {}
    return LlmRuntimeConfig(
        provider=profile.provider,
        base_url=profile.base_url,
        api_key=get_crypto().decrypt(profile.api_key_encrypted),
        model_name=profile.model_name,
        temperature=float(params.get("temperature", 0.4)),
        max_tokens=int(params.get("max_tokens", 4096)),
        timeout_sec=float(params.get("timeout_sec", 120.0)),
        proxy_url=params.get("proxy_url") or None,
        context_window=int(profile.context_window or 64000),
        max_concurrent_chunks=int(params.get("max_concurrent_chunks", 3)),
        supports_multimodal=bool(profile.supports_multimodal),
    )


# Track active summary cancellation events by summary_id
_summary_cancel_events: dict[str, asyncio.Event] = {}
_summary_bg_tasks: dict[str, asyncio.Task] = {}


def cancel_summary_stream(summary_id: str) -> bool:
    ev = _summary_cancel_events.get(summary_id)
    if ev:
        ev.set()
        return True
    return False


async def start_summary_background(summary_id: str) -> None:
    cancel_ev = asyncio.Event()
    _summary_cancel_events[summary_id] = cancel_ev
    bg = asyncio.create_task(_execute_summary_job(summary_id, cancel_ev))
    _summary_bg_tasks[summary_id] = bg


async def _execute_summary_job(summary_id: str, cancel_ev: asyncio.Event) -> None:
    factory = get_session_factory()
    channel = f"summary:{summary_id}"

    try:
        async with factory() as session:
            summary = await session.get(Summary, summary_id)
            if not summary:
                return
            task = await session.get(Task, summary.task_id)
            profile = await session.get(LlmProfile, summary.llm_profile_id) if summary.llm_profile_id else None
            template = await session.get(PromptTemplate, summary.prompt_template_id) if summary.prompt_template_id else None

            if not task or not profile:
                summary.status = "failed"
                summary.error_message = "任务或 LLM 配置档案不存在"
                await session.commit()
                event_bus.publish(channel, "error", {"error": summary.error_message})
                return

            if not template:
                template = await session.get(PromptTemplate, "tpl_general")

            # Load transcript & latest cleaned danmaku
            task_dir = get_task_dir(task.id)
            transcript_segments: list[dict] = []
            tr_file = task_dir / "transcript.json"
            if tr_file.exists():
                try:
                    transcript_segments = json.loads(tr_file.read_text(encoding="utf-8"))
                except Exception:
                    transcript_segments = []

            cleaned_danmaku: list[dict] = []
            dm_file = task_dir / "clean_danmaku.json"
            if dm_file.exists():
                try:
                    cleaned_danmaku = json.loads(dm_file.read_text(encoding="utf-8"))
                except Exception:
                    cleaned_danmaku = []

            _, highlights = compute_density_and_highlights(cleaned_danmaku, task.duration_sec)
            summary.highlights_json = highlights

            cfg = build_llm_runtime_config(profile)
            plan = build_summary_plan(
                video_title=task.title,
                author=task.author,
                duration_sec=task.duration_sec,
                scope=summary.target_scope,
                transcript_segments=transcript_segments,
                cleaned_danmaku=cleaned_danmaku,
                highlights=highlights,
                system_prompt=template.system_prompt if template else "你是专业视频总结助手。",
                user_prompt_template=template.user_prompt_template if template else "请总结《{{video_title}}》：\n{{danmaku_timeline}}",
                context_window=cfg.context_window,
            )

            summary.strategy = plan.strategy
            summary.prompt_tokens = plan.estimated_prompt_tokens
            summary.model_display_name = f"{profile.name} ({profile.model_name})"
            await session.commit()

            # Optional keyframes if multimodal supported
            image_paths: list[Path] = []
            media_res = await session.execute(select(MediaAsset).where(MediaAsset.task_id == task.id))
            media = media_res.scalar_one_or_none()
            if media and media.keyframes_json and cfg.supports_multimodal:
                image_paths = [Path(kf["path"]) for kf in media.keyframes_json if kf.get("path")]

            chunks: list[str] = []
            event_bus.publish(
                channel,
                "meta",
                {
                    "summary_id": summary.id,
                    "strategy": plan.strategy,
                    "prompt_tokens": plan.estimated_prompt_tokens,
                    "highlights": highlights,
                },
            )

            async for ev_type, payload in execute_summary_stream(
                cfg,
                plan,
                video_title=task.title,
                author=task.author,
                duration_sec=task.duration_sec,
                scope=summary.target_scope,
                user_prompt_template=template.user_prompt_template if template else "{{danmaku_timeline}}",
                image_paths=image_paths,
                cancel_event=cancel_ev,
            ):
                if ev_type == "status":
                    event_bus.publish(channel, "status", {"message": payload})
                elif ev_type == "token":
                    chunks.append(payload)
                    event_bus.publish(channel, "token", {"delta": payload})

            full_md = "".join(chunks)
            summary.content_markdown = full_md
            summary.completion_tokens = estimate_tokens(full_md)
            if cancel_ev.is_set():
                summary.status = "cancelled"
                await session.commit()
                event_bus.publish(channel, "cancelled", {"summary_id": summary.id, "content_markdown": full_md})
            else:
                summary.status = "completed"
                await session.commit()
                event_bus.publish(
                    channel,
                    "done",
                    {
                        "summary_id": summary.id,
                        "status": "completed",
                        "completion_tokens": summary.completion_tokens,
                        "highlights": highlights,
                    },
                )
    except Exception as exc:
        async with factory() as session:
            summary = await session.get(Summary, summary_id)
            if summary:
                summary.status = "failed"
                summary.error_message = str(exc)
                await session.commit()
        event_bus.publish(channel, "error", {"error": str(exc), "advice": _advise_for_error(exc)})
    finally:
        _summary_cancel_events.pop(summary_id, None)
        _summary_bg_tasks.pop(summary_id, None)


class TaskQueueManager:
    """In-process zero-dependency asyncio task queue with concurrency control & restart recovery."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._workers: list[asyncio.Task] = []
        self._running_tasks: dict[str, asyncio.Task] = {}
        self._cancel_flags: set[str] = set()
        self._max_concurrent: int = 2
        self._semaphore = asyncio.Semaphore(2)
        self._started = False

    async def start(self, max_concurrent: int = 2) -> None:
        if self._started:
            return
        self._max_concurrent = max(1, min(8, max_concurrent))
        self._semaphore = asyncio.Semaphore(self._max_concurrent)
        self._started = True
        await self.recover_incomplete_tasks()
        # Spawn worker pool (4 consumer loops gated by hot-reloadable semaphore)
        for idx in range(4):
            self._workers.append(asyncio.create_task(self._worker_loop(idx)))

    async def stop(self) -> None:
        self._started = False
        for t in list(self._running_tasks.values()):
            t.cancel()
        for w in self._workers:
            w.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        self._running_tasks.clear()

    def update_concurrency(self, max_concurrent: int) -> None:
        new_val = max(1, min(8, max_concurrent))
        if new_val != self._max_concurrent:
            self._max_concurrent = new_val
            self._semaphore = asyncio.Semaphore(new_val)

    async def recover_incomplete_tasks(self) -> None:
        """Mark interrupted tasks after restart as retryable failed state."""
        factory = get_session_factory()
        async with factory() as session:
            active_states = ("queued", "crawling", "filtering", "transcribing", "summarizing")
            res = await session.execute(select(Task).where(Task.status.in_(active_states)))
            for task in res.scalars().all():
                task.status = "failed"
                task.stage_label = "服务重启中断"
                task.error_message = "服务重启导致任务中断，可点击「断点重试」继续执行。"
            await session.commit()

    async def enqueue(self, task_id: str) -> None:
        self._cancel_flags.discard(task_id)
        await self._queue.put(task_id)

    async def cancel_task(self, task_id: str) -> bool:
        self._cancel_flags.add(task_id)
        running = self._running_tasks.get(task_id)
        if running and not running.done():
            running.cancel()

        factory = get_session_factory()
        async with factory() as session:
            task = await session.get(Task, task_id)
            if not task:
                return False
            if task.status not in ("completed", "failed", "cancelled"):
                await _update_task_state(
                    session, task, status="cancelled", stage_label="已由用户取消"
                )
                await add_task_log(session, task_id, "system", "任务已被用户取消", level="warn")
            return True

    async def _worker_loop(self, _worker_idx: int) -> None:
        while self._started:
            try:
                task_id = await self._queue.get()
            except asyncio.CancelledError:
                break

            if task_id in self._cancel_flags:
                self._queue.task_done()
                continue

            async with self._semaphore:
                runner = asyncio.create_task(self._run_task(task_id))
                self._running_tasks[task_id] = runner
                try:
                    await runner
                except asyncio.CancelledError:
                    pass
                except Exception:
                    # Keep the worker alive no matter what the task raised
                    pass
                finally:
                    self._running_tasks.pop(task_id, None)
                    self._queue.task_done()

    async def _run_task(self, task_id: str) -> None:
        factory = get_session_factory()
        async with factory() as session:
            task = await session.get(Task, task_id)
            if not task or task.status == "cancelled" or task_id in self._cancel_flags:
                return

            try:
                opts = task.options_json or {}
                video_opts = opts.get("video_options") or {}
                dm_opts = opts.get("danmaku_options") or {}
                auto_sum_opts = opts.get("auto_summarize") or {}
                part_index = int(opts.get("part_index", 1) or 1)

                task_dir = get_task_dir(task.id)
                cred_settings = await get_setting_group(session, "credentials")
                asr_settings = await get_setting_group(session, "asr")

                # 1. Resolve adapter & Probe
                await _update_task_state(session, task, status="crawling", progress=5, stage_label="正在解析链接元数据")
                adapter = resolve_adapter(task.source_url)
                cookie_key = f"{adapter.platform_name}_cookie_encrypted"
                cookie = get_crypto().decrypt(cred_settings.get(cookie_key, ""))

                probe_res: ProbeResult = await adapter.probe(task.source_url, cookie=cookie)
                task.platform = probe_res.platform
                task.video_uid = probe_res.video_uid
                task.title = probe_res.title
                task.author = probe_res.author
                task.duration_sec = probe_res.duration_sec
                task.cover_url = probe_res.cover_url

                # Cache cover locally so frontend never hits hotlink 403
                cover_path = task_dir / "cover.jpg"
                if await _download_cover_cache(probe_res.cover_url, cover_path, probe_res.platform):
                    task.cover_url = f"/api/v1/tasks/{task.id}/media/cover"

                meta_path = task_dir / "meta.json"
                meta_path.write_text(
                    json.dumps(
                        {
                            "platform": probe_res.platform,
                            "video_uid": probe_res.video_uid,
                            "source_url": probe_res.source_url,
                            "title": probe_res.title,
                            "author": probe_res.author,
                            "duration_sec": probe_res.duration_sec,
                            "parts": [p.__dict__ for p in probe_res.parts],
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                await session.commit()
                await add_task_log(
                    session,
                    task.id,
                    "probe",
                    f"解析成功：{probe_res.title} ({probe_res.platform} · {probe_res.duration_sec}s)",
                )

                if task_id in self._cancel_flags:
                    return

                # 2. Parallel Crawl (Video/Subtitles and/or Danmaku per crawl_mode)
                want_video = task.crawl_mode in ("video_only", "both")
                want_danmaku = task.crawl_mode in ("danmaku_only", "both")

                # AsyncSession is NOT safe for concurrent use: the two parallel branches
                # below must serialize every DB operation through this lock, otherwise
                # concurrent commits raise IllegalStateChangeError and corrupt the session.
                db_lock = asyncio.Lock()

                async def _safe_log(*args, **kwargs) -> None:
                    async with db_lock:
                        await add_task_log(session, *args, **kwargs)

                async def _crawl_video_branch():
                    if not want_video:
                        return None
                    await _safe_log(
                        task.id,
                        "video",
                        f"开始拉取媒体流（画质: {video_opts.get('quality', '720p')}, 仅音轨: {bool(video_opts.get('audio_only', False))}）",
                    )

                    async def _vprog(pct: int, lbl: str) -> None:
                        mapped = 12 + int(pct * 0.45)
                        event_bus.publish(
                            f"task:{task.id}",
                            "progress",
                            {"task_id": task.id, "status": "crawling", "progress": mapped, "stage_label": lbl, "title": task.title},
                        )

                    return await adapter.download_media(
                        probe_res,
                        task_dir,
                        quality=str(video_opts.get("quality", "720p")),
                        audio_only=bool(video_opts.get("audio_only", False)),
                        download_subtitles=bool(video_opts.get("download_subtitles", True)),
                        cookie=cookie,
                        progress_cb=_vprog,
                    )

                async def _crawl_danmaku_branch():
                    if not want_danmaku:
                        return None
                    if not probe_res.supports_danmaku:
                        await _safe_log(
                            task.id,
                            "danmaku",
                            f"站点 {probe_res.platform} 暂不支持原生弹幕流，跳过弹幕抓取。",
                            level="warn",
                        )
                        return []
                    await _safe_log(task.id, "danmaku", "开始抓取全量原始弹幕")

                    async def _dprog(pct: int, lbl: str) -> None:
                        mapped = 15 + int(pct * 0.45) if not want_video else 20 + int(pct * 0.35)
                        event_bus.publish(
                            f"task:{task.id}",
                            "progress",
                            {"task_id": task.id, "status": "crawling", "progress": mapped, "stage_label": lbl, "title": task.title},
                        )

                    return await adapter.fetch_danmaku(
                        probe_res, cookie=cookie, part_index=part_index, progress_cb=_dprog
                    )

                media_out, raw_danmaku = await asyncio.gather(
                    _crawl_video_branch(), _crawl_danmaku_branch()
                )

                if task_id in self._cancel_flags:
                    return

                # 3. Persist & Filter Danmaku (L1-L4)
                cleaned_danmaku: list[dict] = []
                if want_danmaku and raw_danmaku is not None:
                    await _update_task_state(session, task, status="filtering", progress=65, stage_label="正在执行四级弹幕去噪与复读折叠")
                    raw_file = task_dir / "raw_danmaku.json"
                    raw_file.write_text(json.dumps(raw_danmaku, ensure_ascii=False), encoding="utf-8")

                    preset_id = str(dm_opts.get("filter_preset_id") or "preset_standard")
                    preset = await session.get(FilterPreset, preset_id)
                    if not preset:
                        preset = await session.get(FilterPreset, "preset_standard")
                    rules_cfg = preset.rules_json if preset else {}

                    pipe_out = await asyncio.to_thread(run_danmaku_pipeline, raw_danmaku, rules_cfg)
                    cleaned_danmaku = pipe_out.cleaned

                    clean_file = task_dir / "clean_danmaku.json"
                    clean_file.write_text(json.dumps(pipe_out.cleaned, ensure_ascii=False), encoding="utf-8")

                    blocked_file = task_dir / "blocked_samples.json"
                    blocked_file.write_text(json.dumps(pipe_out.blocked_samples, ensure_ascii=False), encoding="utf-8")

                    ass_path: Path | None = None
                    if dm_opts.get("generate_ass", True) and pipe_out.cleaned:
                        ass_path = export_danmaku_to_ass(
                            pipe_out.cleaned,
                            task_dir / "danmaku.ass",
                            title=task.title,
                        )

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
                    session.add(dm_run)
                    await session.commit()
                    await add_task_log(
                        session,
                        task.id,
                        "filter",
                        f"清洗完成：原始 {pipe_out.raw_count} 条 -> 有效 {pipe_out.cleaned_count} 条（压缩 {pipe_out.stats['reduction_ratio'] * 100:.1f}%，节省约 {pipe_out.stats['estimated_token_saved']} Tokens）",
                    )

                # 4. MediaAsset & Transcript Extraction (3-way fallback)
                if want_video and media_out is not None:
                    await _update_task_state(session, task, status="transcribing", progress=80, stage_label="正在提取字幕 / 语音转写")
                    tr_res = await extract_video_transcript(
                        task_dir,
                        video_path=media_out.video_path,
                        audio_path=media_out.audio_path,
                        subtitle_path=media_out.subtitle_path,
                        asr_settings=asr_settings,
                    )
                    keyframes: list[dict] = []
                    if asr_settings.get("enable_keyframes") and media_out.video_path:
                        _, highlights = compute_density_and_highlights(cleaned_danmaku, task.duration_sec)
                        hl_ts = [float(h["start_sec"]) for h in highlights[:6]] if highlights else None
                        keyframes = await extract_keyframes(
                            media_out.video_path,
                            task_dir,
                            timestamps=hl_ts,
                            scene_threshold=float(asr_settings.get("keyframe_scene_threshold", 0.35)),
                        )

                    existing_media_res = await session.execute(
                        select(MediaAsset).where(MediaAsset.task_id == task.id)
                    )
                    existing_media = existing_media_res.scalar_one_or_none()
                    if existing_media:
                        existing_media.video_path = str(media_out.video_path) if media_out.video_path else None
                        existing_media.audio_path = str(tr_res.audio_path or media_out.audio_path) if (tr_res.audio_path or media_out.audio_path) else None
                        existing_media.subtitle_path = str(media_out.subtitle_path) if media_out.subtitle_path else None
                        existing_media.transcript_path = str(tr_res.transcript_path) if tr_res.transcript_path else None
                        existing_media.transcript_source = tr_res.source
                        existing_media.resolution = media_out.resolution
                        existing_media.file_size_bytes = media_out.file_size_bytes
                        existing_media.keyframes_json = keyframes
                    else:
                        session.add(
                            MediaAsset(
                                task_id=task.id,
                                video_path=str(media_out.video_path) if media_out.video_path else None,
                                audio_path=str(tr_res.audio_path or media_out.audio_path) if (tr_res.audio_path or media_out.audio_path) else None,
                                subtitle_path=str(media_out.subtitle_path) if media_out.subtitle_path else None,
                                transcript_path=str(tr_res.transcript_path) if tr_res.transcript_path else None,
                                transcript_source=tr_res.source,
                                resolution=media_out.resolution,
                                file_size_bytes=media_out.file_size_bytes,
                                keyframes_json=keyframes,
                            )
                        )
                    await session.commit()

                    if tr_res.segments:
                        await add_task_log(
                            session,
                            task.id,
                            "asr",
                            f"字幕/转写完成（来源: {tr_res.source}，共 {len(tr_res.segments)} 句）",
                        )
                    elif tr_res.notice:
                        await add_task_log(
                            session, task.id, "asr", tr_res.notice, level="warn"
                        )

                # 5. Optional Auto-Summarize
                if auto_sum_opts.get("enabled"):
                    profile_id = auto_sum_opts.get("llm_profile_id")
                    profile: LlmProfile | None = None
                    if profile_id and profile_id != "default":
                        profile = await session.get(LlmProfile, profile_id)
                    if not profile:
                        res_p = await session.execute(
                            select(LlmProfile).order_by(LlmProfile.is_default.desc(), LlmProfile.created_at.asc())
                        )
                        profile = res_p.scalars().first()

                    if profile:
                        await _update_task_state(session, task, status="summarizing", progress=92, stage_label="已触发自动 AI 总结")
                        default_scope = (
                            "danmaku"
                            if task.crawl_mode == "danmaku_only"
                            else ("video" if task.crawl_mode == "video_only" else "combined")
                        )
                        scope = str(auto_sum_opts.get("scope") or default_scope)
                        tpl_id = str(auto_sum_opts.get("prompt_template_id") or "tpl_general")
                        summary = Summary(
                            task_id=task.id,
                            llm_profile_id=profile.id,
                            prompt_template_id=tpl_id,
                            target_scope=scope,
                            model_display_name=f"{profile.name} ({profile.model_name})",
                            status="streaming",
                        )
                        session.add(summary)
                        await session.commit()
                        await start_summary_background(summary.id)
                        await add_task_log(
                            session, task.id, "llm", f"已自动启动 AI 总结（模型: {profile.name}，范围: {scope}）"
                        )
                    else:
                        await add_task_log(
                            session,
                            task.id,
                            "llm",
                            "尚未配置 LLM 档案，已跳过自动总结。采集与清洗结果已完整保存，随时可配置 Key 后一键总结。",
                            level="warn",
                        )

                await _update_task_state(session, task, status="completed", progress=100, stage_label="采集与处理完成")

            except asyncio.CancelledError:
                await self._mark_task_terminal(task_id, status="cancelled", stage_label="任务已取消")
                raise
            except Exception as exc:
                err_msg = str(exc) or type(exc).__name__
                await self._mark_task_terminal(
                    task_id,
                    status="failed",
                    stage_label="执行失败",
                    error_message=err_msg,
                    advice=_advise_for_error(exc),
                )

    async def _mark_task_terminal(
        self,
        task_id: str,
        *,
        status: str,
        stage_label: str,
        error_message: str | None = None,
        advice: str | None = None,
    ) -> None:
        """Persist a terminal state using a FRESH session, since the worker session may be broken."""
        factory = get_session_factory()
        try:
            async with factory() as session:
                task = await session.get(Task, task_id)
                if not task:
                    return
                await _update_task_state(
                    session, task, status=status, stage_label=stage_label, error_message=error_message
                )
                if error_message:
                    await add_task_log(
                        session, task_id, "error", error_message, level="error", advice=advice
                    )
        except Exception:
            # Last resort: never let state-persistence failures kill the worker loop
            pass


task_queue = TaskQueueManager()
