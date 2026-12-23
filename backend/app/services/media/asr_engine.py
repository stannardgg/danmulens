from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
import httpx

from app.services.media.ffmpeg_utils import extract_audio_for_asr, is_ffmpeg_available
from app.services.media.subtitle_extractor import parse_subtitle_file, save_transcript_json
from app.utils.crypto import get_crypto


@dataclass
class TranscriptResult:
    segments: list[dict]
    source: str  # platform_subtitle | cloud_whisper | local_whisper | none
    transcript_path: Path | None = None
    audio_path: Path | None = None
    notice: str | None = None


async def _transcribe_cloud_whisper(
    audio_path: Path,
    *,
    api_base: str,
    api_key: str,
    model: str = "whisper-1",
) -> list[dict]:
    url = api_base.rstrip("/") + "/audio/transcriptions"
    headers = {"Authorization": f"Bearer {api_key}"}
    data = {
        "model": model,
        "response_format": "verbose_json",
        "timestamp_granularities[]": "segment",
    }
    async with httpx.AsyncClient(timeout=180.0) as client:
        with audio_path.open("rb") as fp:
            files = {"file": (audio_path.name, fp, "audio/mp4")}
            resp = await client.post(url, headers=headers, data=data, files=files)
            resp.raise_for_status()
            payload = resp.json()

    segments: list[dict] = []
    for seg in payload.get("segments") or []:
        text = str(seg.get("text") or "").strip()
        if text:
            segments.append(
                {
                    "start_sec": round(float(seg.get("start", 0.0)), 2),
                    "end_sec": round(float(seg.get("end", 0.0)), 2),
                    "text": text,
                }
            )
    if not segments and payload.get("text"):
        segments.append({"start_sec": 0.0, "end_sec": 0.0, "text": str(payload["text"]).strip()})
    return segments


async def _transcribe_local_faster_whisper(
    audio_path: Path,
    *,
    model_size: str = "small",
    device: str = "auto",
) -> list[dict]:
    def _run() -> list[dict]:
        from faster_whisper import WhisperModel  # type: ignore

        compute_type = "int8" if device == "cpu" else "default"
        model = WhisperModel(model_size, device=device, compute_type=compute_type)
        segs, _ = model.transcribe(str(audio_path), beam_size=5)
        result = []
        for s in segs:
            txt = (s.text or "").strip()
            if txt:
                result.append(
                    {
                        "start_sec": round(float(s.start), 2),
                        "end_sec": round(float(s.end), 2),
                        "text": txt,
                    }
                )
        return result

    return await asyncio.to_thread(_run)


async def extract_video_transcript(
    task_dir: Path,
    *,
    video_path: Path | None,
    audio_path: Path | None,
    subtitle_path: Path | None,
    asr_settings: dict,
) -> TranscriptResult:
    """
    Three-way intelligent video transcript fallback pipeline:
      1. Platform CC / AI Subtitle (fast, zero compute cost)
      2. Cloud Whisper API (if API key configured)
      3. Local faster-whisper (if installed & enabled)
      4. Graceful fallback notice (metadata + danmaku summarization still works seamlessly)
    """
    transcript_out = task_dir / "transcript.json"

    # 1. Platform subtitle first
    if subtitle_path and subtitle_path.exists():
        segments = parse_subtitle_file(subtitle_path)
        if segments:
            save_transcript_json(segments, transcript_out)
            return TranscriptResult(
                segments=segments,
                source="platform_subtitle",
                transcript_path=transcript_out,
                audio_path=audio_path,
            )

    strategy = str(asr_settings.get("strategy") or "subtitle_first")
    # Ensure we have an audio track if video exists and ASR may run
    effective_audio = audio_path
    cloud_key = get_crypto().decrypt(asr_settings.get("cloud_api_key_encrypted", ""))

    can_cloud = bool(cloud_key) and strategy in ("subtitle_first", "cloud_whisper", "multimodal_first")
    can_local = strategy in ("subtitle_first", "local_whisper")

    if not effective_audio and video_path and video_path.exists() and (can_cloud or can_local):
        if is_ffmpeg_available():
            try:
                effective_audio = await extract_audio_for_asr(video_path, task_dir / "audio.m4a")
            except Exception as exc:
                return TranscriptResult(
                    segments=[],
                    source="none",
                    notice=f"音轨提取失败（{exc}），将仅使用元数据与弹幕进行总结。",
                )

    # 2. Cloud Whisper API
    if can_cloud and effective_audio and effective_audio.exists():
        try:
            segs = await _transcribe_cloud_whisper(
                effective_audio,
                api_base=str(asr_settings.get("cloud_api_base") or "https://api.openai.com/v1"),
                api_key=cloud_key,
                model=str(asr_settings.get("cloud_model") or "whisper-1"),
            )
            if segs:
                save_transcript_json(segs, transcript_out)
                return TranscriptResult(
                    segments=segs,
                    source="cloud_whisper",
                    transcript_path=transcript_out,
                    audio_path=effective_audio,
                )
        except Exception as exc:
            return TranscriptResult(
                segments=[],
                source="none",
                audio_path=effective_audio,
                notice=f"云端 Whisper 转写失败（{exc}），已降级为元数据/弹幕总结。",
            )

    # 3. Local faster-whisper (optional dependency)
    if can_local and effective_audio and effective_audio.exists():
        try:
            import importlib.util

            if importlib.util.find_spec("faster_whisper") is not None:
                segs = await _transcribe_local_faster_whisper(
                    effective_audio,
                    model_size=str(asr_settings.get("local_model_size") or "small"),
                    device=str(asr_settings.get("local_device") or "auto"),
                )
                if segs:
                    save_transcript_json(segs, transcript_out)
                    return TranscriptResult(
                        segments=segs,
                        source="local_whisper",
                        transcript_path=transcript_out,
                        audio_path=effective_audio,
                    )
        except Exception as exc:
            return TranscriptResult(
                segments=[],
                source="none",
                audio_path=effective_audio,
                notice=f"本地 faster-whisper 转写异常（{exc}），已降级。",
            )

    # 4. Graceful notice
    return TranscriptResult(
        segments=[],
        source="none",
        audio_path=effective_audio,
        notice="未检测到平台字幕且未启用云端/本地 ASR 语音转写。可在“设置 -> 语音转写”配置 Whisper API 或安装 faster-whisper，当前仍可正常生成弹幕/元数据总结。",
    )
