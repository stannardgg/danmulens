from __future__ import annotations

import asyncio
import shutil
from pathlib import Path


def is_ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


async def extract_audio_for_asr(video_path: Path, output_audio_path: Path) -> Path:
    """
    Extract lightweight mono 16kHz audio suitable for Whisper/ASR using strict argv array (no shell=True).
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("系统未检测到 FFmpeg，请先安装 FFmpeg（macOS: brew install ffmpeg）")

    output_audio_path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "48k",
        str(output_audio_path),
    ]
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0 or not output_audio_path.exists():
        err_msg = stderr.decode("utf-8", errors="ignore")[-400:]
        raise RuntimeError(f"FFmpeg 音轨提取失败: {err_msg}")
    return output_audio_path


async def extract_keyframes(
    video_path: Path,
    output_dir: Path,
    *,
    timestamps: list[float] | None = None,
    scene_threshold: float = 0.35,
    max_frames: int = 8,
) -> list[dict]:
    """
    Extract representative keyframes either at highlight timestamps or via FFmpeg scene change detection.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin or not video_path.exists():
        return []

    frames_dir = output_dir / "keyframes"
    frames_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []

    if timestamps:
        for idx, ts in enumerate(timestamps[:max_frames], 1):
            out_file = frames_dir / f"kf_{idx:02d}_{int(ts)}s.jpg"
            args = [
                ffmpeg_bin,
                "-y",
                "-ss",
                f"{max(0.0, ts):.2f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-q:v",
                "4",
                str(out_file),
            ]
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.communicate()
            if out_file.exists():
                results.append({"time_sec": round(ts, 1), "path": str(out_file)})
    else:
        pattern = str(frames_dir / "scene_%02d.jpg")
        args = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(video_path),
            "-vf",
            f"select='gt(scene,{scene_threshold:.2f})',scale=960:-1",
            "-vsync",
            "vfr",
            "-frames:v",
            str(max_frames),
            "-q:v",
            "5",
            pattern,
        ]
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.communicate()
        for idx, img in enumerate(sorted(frames_dir.glob("scene_*.jpg")), 1):
            results.append({"time_sec": float(idx), "path": str(img)})

    return results
