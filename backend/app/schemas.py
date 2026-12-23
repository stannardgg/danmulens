from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


# --- Probe ---
class ProbeRequest(BaseModel):
    url: str = Field(..., min_length=3, max_length=2048)


class PagePartOut(BaseModel):
    page: int
    cid: str
    title: str
    duration_sec: int = 0


class DuplicateTaskHint(BaseModel):
    task_id: str
    crawl_mode: str
    status: str
    created_at: datetime


class ProbeResponse(BaseModel):
    platform: str
    video_uid: str
    source_url: str
    title: str
    author: str
    cover_url: str
    duration_sec: int
    supports_danmaku: bool
    estimated_danmaku_count: int | None = None
    available_qualities: list[str]
    available_subtitles: list[str]
    parts: list[PagePartOut] = Field(default_factory=list)
    duplicate_task: DuplicateTaskHint | None = None


# --- Tasks ---
class VideoOptions(BaseModel):
    quality: str = "720p"
    audio_only: bool = False
    download_subtitles: bool = True


class DanmakuOptions(BaseModel):
    filter_preset_id: str = "preset_standard"
    generate_ass: bool = True


class AutoSummarizeOptions(BaseModel):
    enabled: bool = False
    scope: Literal["video", "danmaku", "combined"] = "combined"
    llm_profile_id: str = "default"
    prompt_template_id: str = "tpl_general"


class CreateTaskRequest(BaseModel):
    url: str = Field(..., min_length=3, max_length=2048)
    crawl_mode: Literal["danmaku_only", "video_only", "both"] = "both"
    part_index: int = 1
    video_options: VideoOptions = Field(default_factory=VideoOptions)
    danmaku_options: DanmakuOptions = Field(default_factory=DanmakuOptions)
    auto_summarize: AutoSummarizeOptions = Field(default_factory=AutoSummarizeOptions)


class BatchCreateTasksRequest(BaseModel):
    url: str = Field(..., min_length=3, max_length=2048)
    part_indices: list[int] = Field(..., min_length=1, max_length=50)
    crawl_mode: Literal["danmaku_only", "video_only", "both"] = "both"
    video_options: VideoOptions = Field(default_factory=VideoOptions)
    danmaku_options: DanmakuOptions = Field(default_factory=DanmakuOptions)
    auto_summarize: AutoSummarizeOptions = Field(default_factory=AutoSummarizeOptions)


class MediaAssetOut(BaseModel):
    has_video: bool
    has_audio: bool
    has_subtitle: bool
    has_transcript: bool
    transcript_source: str
    resolution: str
    file_size_bytes: int
    keyframes_count: int = 0


class DanmakuRunOut(BaseModel):
    id: str
    preset_id: str | None
    raw_count: int
    cleaned_count: int
    folded_count: int
    has_ass: bool
    filter_stats: dict[str, Any]
    created_at: datetime


class SummaryOut(BaseModel):
    id: str
    task_id: str
    llm_profile_id: str | None
    prompt_template_id: str | None
    target_scope: str
    model_display_name: str
    content_markdown: str
    highlights: list[dict[str, Any]]
    prompt_tokens: int
    completion_tokens: int
    strategy: str
    status: str
    error_message: str | None = None
    created_at: datetime


class TaskLogOut(BaseModel):
    id: int
    level: str
    stage: str
    message: str
    advice: str | None = None
    created_at: datetime


class TaskListItemOut(BaseModel):
    id: str
    source_url: str
    platform: str
    video_uid: str
    title: str
    author: str
    cover_url: str
    duration_sec: int
    crawl_mode: str
    status: str
    stage_label: str
    progress: int
    error_message: str | None = None
    raw_danmaku_count: int = 0
    cleaned_danmaku_count: int = 0
    summaries_count: int = 0
    media_size_bytes: int = 0
    has_video_file: bool = False
    created_at: datetime
    updated_at: datetime


class TaskDetailOut(BaseModel):
    id: str
    source_url: str
    platform: str
    video_uid: str
    title: str
    author: str
    cover_url: str
    duration_sec: int
    crawl_mode: str
    status: str
    stage_label: str
    progress: int
    options: dict[str, Any]
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    media_asset: MediaAssetOut | None = None
    latest_danmaku_run: DanmakuRunOut | None = None
    summaries: list[SummaryOut] = Field(default_factory=list)
    logs: list[TaskLogOut] = Field(default_factory=list)


# --- Danmaku Refilter & Sandbox ---
class RefilterRequest(BaseModel):
    filter_preset_id: str | None = None
    rules_override: dict[str, Any] | None = None
    add_whitelist_words: list[str] = Field(default_factory=list)
    generate_ass: bool = True


class FilterPresetIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    rules_json: dict[str, Any] = Field(default_factory=dict)


class FilterPreviewRequest(BaseModel):
    sample_lines: list[str] = Field(..., min_length=1, max_length=1000)
    filter_preset_id: str | None = None
    rules_json: dict[str, Any] | None = None


# --- Summaries & Chat ---
class CreateSummaryRequest(BaseModel):
    scope: Literal["video", "danmaku", "combined"] = "combined"
    llm_profile_id: str | None = None
    prompt_template_id: str = "tpl_general"


class EstimateSummaryRequest(BaseModel):
    scope: Literal["video", "danmaku", "combined"] = "combined"
    llm_profile_id: str | None = None
    prompt_template_id: str = "tpl_general"


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    llm_profile_id: str | None = None


# --- LLM Profiles ---
class LlmProfileIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    provider: Literal["openai_compat", "gemini", "anthropic", "ollama"] = "openai_compat"
    provider_preset: str = "deepseek"
    base_url: str = ""
    api_key: str | None = None  # None means keep existing on update
    model_name: str = Field(..., min_length=1, max_length=128)
    context_window: int = Field(default=64000, ge=4096, le=2000000)
    supports_multimodal: bool = False
    default_params_json: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False


class LlmProfileTestRequest(BaseModel):
    profile_id: str | None = None
    provider: Literal["openai_compat", "gemini", "anthropic", "ollama"] = "openai_compat"
    base_url: str = ""
    api_key: str = ""
    model_name: str = ""
    proxy_url: str | None = None


# --- Prompt Templates ---
class PromptTemplateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    scope: Literal["video", "danmaku", "combined", "all"] = "all"
    system_prompt: str = Field(..., min_length=1)
    user_prompt_template: str = Field(..., min_length=1)


# --- Settings ---
class SettingsUpdateRequest(BaseModel):
    system: dict[str, Any] | None = None
    asr: dict[str, Any] | None = None
    credentials: dict[str, Any] | None = None
