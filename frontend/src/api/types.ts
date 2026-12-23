export type CrawlMode = 'danmaku_only' | 'video_only' | 'both'
export type SummaryScope = 'video' | 'danmaku' | 'combined'
export type TaskStatus =
  | 'queued'
  | 'crawling'
  | 'filtering'
  | 'transcribing'
  | 'summarizing'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface PagePart {
  page: number
  cid: string
  title: string
  duration_sec: number
}

export interface DuplicateTaskHint {
  task_id: string
  crawl_mode: CrawlMode
  status: TaskStatus
  created_at: string
}

export interface ProbeResponse {
  platform: string
  video_uid: string
  source_url: string
  title: string
  author: string
  cover_url: string
  duration_sec: number
  supports_danmaku: boolean
  estimated_danmaku_count: number | null
  available_qualities: string[]
  available_subtitles: string[]
  parts: PagePart[]
  duplicate_task: DuplicateTaskHint | null
}

export interface FilterBreakdown {
  spam_ad_blocked: number
  low_value_template_blocked: number
  invalid_char_blocked: number
  toxic_or_spoiler_blocked: number
  custom_rule_blocked: number
  same_user_flood_blocked: number
  group_repeat_folded: number
  info_density_blocked: number
}

export interface FilterStats {
  raw_count: number
  cleaned_count: number
  reduction_ratio: number
  breakdown: FilterBreakdown
  estimated_token_saved: number
  raw_estimated_tokens?: number
  cleaned_estimated_tokens?: number
}

export interface MediaAsset {
  has_video: boolean
  has_audio: boolean
  has_subtitle: boolean
  has_transcript: boolean
  transcript_source: string
  resolution: string
  file_size_bytes: number
  keyframes_count: number
}

export interface DanmakuRun {
  id: string
  preset_id: string | null
  raw_count: number
  cleaned_count: number
  folded_count: number
  has_ass: boolean
  filter_stats: FilterStats
  created_at: string
}

export interface HighlightMoment {
  start_sec: number
  end_sec: number
  timecode: string
  weighted_count: number
  z_score: number
  top_danmaku: { text: string; repeat_count: number; time_sec: number }[]
}

export interface DensityBucket {
  index: number
  start_sec: number
  end_sec: number
  label: string
  count: number
  weighted_count: number
  z_score: number
  is_highlight: boolean
  top_danmaku: { text: string; repeat_count: number; time_sec: number }[]
}

export interface SummaryItem {
  id: string
  task_id: string
  llm_profile_id: string | null
  prompt_template_id: string | null
  target_scope: SummaryScope
  model_display_name: string
  content_markdown: string
  highlights: HighlightMoment[]
  prompt_tokens: number
  completion_tokens: number
  strategy: 'direct' | 'map_reduce'
  status: 'streaming' | 'completed' | 'failed' | 'cancelled'
  error_message?: string | null
  created_at: string
}

export interface TaskLog {
  id: number
  level: 'info' | 'warn' | 'error'
  stage: string
  message: string
  advice?: string | null
  created_at: string
}

export interface TaskListItem {
  id: string
  source_url: string
  platform: string
  video_uid: string
  title: string
  author: string
  cover_url: string
  duration_sec: number
  crawl_mode: CrawlMode
  status: TaskStatus
  stage_label: string
  progress: number
  error_message?: string | null
  raw_danmaku_count: number
  cleaned_danmaku_count: number
  summaries_count: number
  media_size_bytes: number
  has_video_file: boolean
  created_at: string
  updated_at: string
}

export interface TaskDetail {
  id: string
  source_url: string
  platform: string
  video_uid: string
  title: string
  author: string
  cover_url: string
  duration_sec: number
  crawl_mode: CrawlMode
  status: TaskStatus
  stage_label: string
  progress: number
  options: Record<string, unknown>
  error_message?: string | null
  created_at: string
  updated_at: string
  media_asset: MediaAsset | null
  latest_danmaku_run: DanmakuRun | null
  summaries: SummaryItem[]
  logs: TaskLog[]
}

export interface CleanedDanmakuItem {
  time_sec: number
  text: string
  mode: number
  color: string
  user_hash: string
  repeat_count: number
  window_span_sec: number
  is_clustered: boolean
  emotion_multiplier?: number
  info_score?: number
}

export interface BlockedDanmakuItem {
  time_sec: number
  text: string
  user_hash: string
  category: string
  reason: string
}

export interface DanmakuQueryResponse {
  view: 'cleaned' | 'blocked' | 'raw'
  total: number
  page: number
  page_size: number
  items: (CleanedDanmakuItem | BlockedDanmakuItem)[]
  density_buckets: DensityBucket[]
  highlights: HighlightMoment[]
  filter_stats: FilterStats | null
  preset_id: string | null
}

export interface FilterRulesConfig {
  l1_normalize?: boolean
  l1_compress_elongated?: boolean
  l1_trad_to_simp?: boolean
  l2_block_ads?: boolean
  l2_block_low_value?: boolean
  l2_block_invalid_chars?: boolean
  l2_keep_numeric_emotion?: boolean
  l2_block_toxic?: boolean
  l2_block_spoilers?: boolean
  l2_min_length?: number
  l3_same_user_flood?: boolean
  l3_user_window_sec?: number
  l3_user_max_similar?: number
  l3_user_similarity?: number
  l3_group_fold?: boolean
  l3_group_window_sec?: number
  l3_group_similarity?: number
  l3_drop_pure_emotion_clusters?: boolean
  l4_block_gibberish?: boolean
  l4_info_density_filter?: boolean
  l4_min_info_score?: number
  l4_llm_denoise?: boolean
  custom_blacklist_regex?: string[]
  custom_blacklist_words?: string[]
  custom_whitelist_words?: string[]
}

export interface FilterPreset {
  id: string
  name: string
  description: string
  is_builtin: boolean
  rules_json: FilterRulesConfig
  updated_at: string
}

export interface LlmProviderPreset {
  id: string
  label: string
  provider: 'openai_compat' | 'gemini' | 'anthropic' | 'ollama'
  base_url: string
  requires_key: boolean
  supports_multimodal: boolean
  default_context_window: number
  suggested_models: string[]
  description: string
}

export interface LlmProfile {
  id: string
  name: string
  provider: 'openai_compat' | 'gemini' | 'anthropic' | 'ollama'
  provider_preset: string
  base_url: string
  api_key_masked: string
  has_api_key: boolean
  model_name: string
  context_window: number
  supports_multimodal: boolean
  default_params_json: {
    temperature?: number
    max_tokens?: number
    timeout_sec?: number
    proxy_url?: string
    max_concurrent_chunks?: number
  }
  is_default: boolean
}

export interface PromptTemplate {
  id: string
  name: string
  description: string
  scope: 'video' | 'danmaku' | 'combined' | 'all'
  system_prompt: string
  user_prompt_template: string
  is_builtin: boolean
  updated_at: string
}

export interface ChatMessageItem {
  id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
}

export interface AppSettingsPayload {
  system: {
    max_concurrent_tasks: number
    storage_soft_limit_gb: number
    data_retention_days: number
    auto_clean_media: boolean
    default_quality: string
    default_filter_preset_id: string
  }
  asr: {
    strategy: 'subtitle_first' | 'cloud_whisper' | 'local_whisper' | 'multimodal_first'
    cloud_api_base: string
    cloud_model: string
    cloud_api_key_masked: string
    has_cloud_api_key: boolean
    local_model_size: string
    local_device: string
    enable_keyframes: boolean
    keyframe_scene_threshold: number
  }
  credentials: {
    bilibili_has_cookie: boolean
    bilibili_cookie_masked: string
    youtube_has_cookie: boolean
    youtube_cookie_masked: string
    acfun_has_cookie: boolean
    acfun_cookie_masked: string
    niconico_has_cookie: boolean
    niconico_cookie_masked: string
  }
  disk: {
    total_bytes: number
    media_bytes: number
    data_bytes: number
    soft_limit_bytes: number
    usage_ratio: number
  }
  capabilities: {
    ffmpeg_available: boolean
  }
}
