from __future__ import annotations

import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex[:12]
    return f"{prefix}_{raw}" if prefix else raw


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: new_id("tsk"))
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    platform: Mapped[str] = mapped_column(String(32), default="unknown", index=True)
    video_uid: Mapped[str] = mapped_column(String(128), default="", index=True)
    title: Mapped[str] = mapped_column(String(512), default="解析中...")
    author: Mapped[str] = mapped_column(String(256), default="")
    cover_url: Mapped[str] = mapped_column(Text, default="")
    duration_sec: Mapped[int] = mapped_column(Integer, default=0)
    crawl_mode: Mapped[str] = mapped_column(String(32), default="both", index=True)  # danmaku_only | video_only | both
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)  # queued | crawling | filtering | transcribing | summarizing | completed | failed | cancelled
    stage_label: Mapped[str] = mapped_column(String(128), default="排队中")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    options_json: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    media_asset: Mapped[MediaAsset | None] = relationship(
        back_populates="task", uselist=False, cascade="all, delete-orphan"
    )
    danmaku_runs: Mapped[list[DanmakuRun]] = relationship(
        back_populates="task", cascade="all, delete-orphan", order_by="desc(DanmakuRun.created_at)"
    )
    summaries: Mapped[list[Summary]] = relationship(
        back_populates="task", cascade="all, delete-orphan", order_by="desc(Summary.created_at)"
    )
    logs: Mapped[list[TaskLog]] = relationship(
        back_populates="task", cascade="all, delete-orphan", order_by="asc(TaskLog.created_at)"
    )


class MediaAsset(Base):
    __tablename__ = "media_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: new_id("med"))
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), unique=True, index=True)
    video_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    subtitle_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript_source: Mapped[str] = mapped_column(String(64), default="none")  # platform_subtitle | cloud_whisper | local_whisper | multimodal | none
    resolution: Mapped[str] = mapped_column(String(32), default="")
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    keyframes_json: Mapped[list] = mapped_column(JSON, default=list)

    task: Mapped[Task] = relationship(back_populates="media_asset")


class FilterPreset(Base):
    __tablename__ = "filter_presets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("flt"))
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    rules_json: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DanmakuRun(Base):
    __tablename__ = "danmaku_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: new_id("dmr"))
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    preset_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("filter_presets.id", ondelete="SET NULL"), nullable=True)
    raw_file_path: Mapped[str] = mapped_column(Text, default="")
    cleaned_file_path: Mapped[str] = mapped_column(Text, default="")
    blocked_file_path: Mapped[str] = mapped_column(Text, default="")
    ass_file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_count: Mapped[int] = mapped_column(Integer, default=0)
    cleaned_count: Mapped[int] = mapped_column(Integer, default=0)
    folded_count: Mapped[int] = mapped_column(Integer, default=0)
    filter_stats_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    task: Mapped[Task] = relationship(back_populates="danmaku_runs")


class LlmProfile(Base):
    __tablename__ = "llm_profiles"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("llm"))
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)  # openai_compat | gemini | anthropic | ollama
    provider_preset: Mapped[str] = mapped_column(String(64), default="deepseek")
    base_url: Mapped[str] = mapped_column(Text, default="")
    api_key_encrypted: Mapped[str] = mapped_column(Text, default="")
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    context_window: Mapped[int] = mapped_column(Integer, default=64000)
    supports_multimodal: Mapped[bool] = mapped_column(Boolean, default=False)
    default_params_json: Mapped[dict] = mapped_column(JSON, default=dict)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PromptTemplate(Base):
    __tablename__ = "prompt_templates"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("tpl"))
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    scope: Mapped[str] = mapped_column(String(32), default="combined")  # video | danmaku | combined | all
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    user_prompt_template: Mapped[str] = mapped_column(Text, nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Summary(Base):
    __tablename__ = "summaries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: new_id("sum"))
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    llm_profile_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("llm_profiles.id", ondelete="SET NULL"), nullable=True)
    prompt_template_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("prompt_templates.id", ondelete="SET NULL"), nullable=True)
    target_scope: Mapped[str] = mapped_column(String(32), default="combined")  # video | danmaku | combined
    model_display_name: Mapped[str] = mapped_column(String(128), default="")
    content_markdown: Mapped[str] = mapped_column(Text, default="")
    highlights_json: Mapped[list] = mapped_column(JSON, default=list)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    strategy: Mapped[str] = mapped_column(String(32), default="direct")  # direct | map_reduce
    status: Mapped[str] = mapped_column(String(32), default="streaming")  # streaming | completed | failed | cancelled
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    task: Mapped[Task] = relationship(back_populates="summaries")
    chat_messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="summary", cascade="all, delete-orphan", order_by="asc(ChatMessage.created_at)"
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: new_id("msg"))
    summary_id: Mapped[str] = mapped_column(String(36), ForeignKey("summaries.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    summary: Mapped[Summary] = relationship(back_populates="chat_messages")


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_json: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class TaskLog(Base):
    __tablename__ = "task_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(16), default="info")  # info | warn | error
    stage: Mapped[str] = mapped_column(String(32), default="system")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    advice: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    task: Mapped[Task] = relationship(back_populates="logs")
