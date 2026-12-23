from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

from app.config import get_settings

_SAFE_FILENAME_RE = re.compile(r"[^\w\u4e00-\u9fff\-_. ]+")


def sanitize_filename(name: str, fallback: str = "danmulens_export", max_len: int = 80) -> str:
    """Whitelist-sanitize download filenames to eliminate path traversal and unsafe characters."""
    cleaned = _SAFE_FILENAME_RE.sub("_", (name or "").strip())
    cleaned = cleaned.replace("..", "_").strip(" .-_")
    if not cleaned:
        cleaned = fallback
    return cleaned[:max_len]


def get_task_dir(task_id: str) -> Path:
    """Return isolated directory for a task under data/tasks/<task_id>, preventing path traversal."""
    safe_id = re.sub(r"[^A-Za-z0-9_\-]", "", task_id)
    if not safe_id or safe_id != task_id:
        raise ValueError("Invalid task_id")
    base = get_settings().tasks_dir.resolve()
    target = (base / safe_id).resolve()
    if base not in target.parents:
        raise ValueError("Path traversal detected")
    target.mkdir(parents=True, exist_ok=True)
    return target


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for root, _, files in os.walk(path):
        for fname in files:
            fpath = Path(root) / fname
            try:
                total += fpath.stat().st_size
            except OSError:
                continue
    return total


def get_disk_usage_summary() -> dict:
    settings = get_settings()
    tasks_bytes = dir_size_bytes(settings.tasks_dir)
    exports_bytes = dir_size_bytes(settings.exports_dir)
    db_bytes = settings.db_path.stat().st_size if settings.db_path.exists() else 0

    media_bytes = 0
    if settings.tasks_dir.exists():
        for ext in ("*.mp4", "*.mkv", "*.webm", "*.m4a", "*.mp3", "*.wav"):
            for f in settings.tasks_dir.rglob(ext):
                try:
                    media_bytes += f.stat().st_size
                except OSError:
                    continue

    total_bytes = tasks_bytes + exports_bytes + db_bytes
    limit_bytes = int(settings.storage_soft_limit_gb * 1024 * 1024 * 1024)
    return {
        "total_bytes": total_bytes,
        "media_bytes": media_bytes,
        "data_bytes": max(0, total_bytes - media_bytes),
        "soft_limit_bytes": limit_bytes,
        "usage_ratio": round(total_bytes / limit_bytes, 4) if limit_bytes > 0 else 0.0,
    }


def cleanup_old_media_files(retention_days: int) -> dict:
    """
    Delete large media files (video/audio) older than retention_days while preserving
    lightweight cleaned danmaku, raw danmaku, transcripts, and DB summaries.
    """
    settings = get_settings()
    cutoff = time.time() - max(0, retention_days) * 86400
    removed_files = 0
    freed_bytes = 0

    if settings.tasks_dir.exists():
        for ext in ("*.mp4", "*.mkv", "*.webm", "*.m4a", "*.mp3", "*.wav"):
            for f in settings.tasks_dir.rglob(ext):
                try:
                    st = f.stat()
                    if st.st_mtime < cutoff:
                        freed_bytes += st.st_size
                        f.unlink()
                        removed_files += 1
                except OSError:
                    continue

    # Also clean stale temporary exports older than 1 day
    export_cutoff = time.time() - 86400
    if settings.exports_dir.exists():
        for f in settings.exports_dir.iterdir():
            try:
                if f.stat().st_mtime < export_cutoff:
                    if f.is_dir():
                        freed_bytes += dir_size_bytes(f)
                        shutil.rmtree(f, ignore_errors=True)
                    else:
                        freed_bytes += f.stat().st_size
                        f.unlink()
                    removed_files += 1
            except OSError:
                continue

    return {"removed_files": removed_files, "freed_bytes": freed_bytes}


def remove_task_media_only(task_id: str) -> int:
    """Delete video/audio files for a task while preserving danmaku, transcript, and metadata."""
    tdir = get_task_dir(task_id)
    freed = 0
    for ext in ("*.mp4", "*.mkv", "*.webm", "*.m4a", "*.mp3", "*.wav"):
        for f in tdir.glob(ext):
            try:
                freed += f.stat().st_size
                f.unlink()
            except OSError:
                continue
    return freed


def remove_task_directory(task_id: str) -> int:
    tdir = get_task_dir(task_id)
    freed = dir_size_bytes(tdir)
    shutil.rmtree(tdir, ignore_errors=True)
    return freed
