import type {
  AppSettingsPayload,
  ChatMessageItem,
  CrawlMode,
  DanmakuQueryResponse,
  DanmakuRun,
  FilterPreset,
  FilterRulesConfig,
  LlmProfile,
  LlmProviderPreset,
  ProbeResponse,
  PromptTemplate,
  SummaryItem,
  SummaryScope,
  TaskDetail,
  TaskListItem,
} from './types'

const BASE = '/api/v1'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  })
  if (!res.ok) {
    let msg = `请求失败 (${res.status})`
    try {
      const data = await res.json()
      if (data?.detail) {
        msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
      }
    } catch {
      // ignore non-JSON body
    }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

export const api = {
  // Probe
  probeUrl: (url: string) =>
    request<ProbeResponse>('/probe', {
      method: 'POST',
      body: JSON.stringify({ url }),
    }),

  // Tasks
  listTasks: (params?: {
    page?: number
    page_size?: number
    crawl_mode?: string
    status?: string
    platform?: string
    q?: string
  }) => {
    const qs = new URLSearchParams()
    if (params) {
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
      })
    }
    const query = qs.toString()
    return request<{ items: TaskListItem[]; total: number; page: number; page_size: number }>(
      `/tasks${query ? `?${query}` : ''}`
    )
  },

  getTask: (taskId: string) => request<TaskDetail>(`/tasks/${taskId}`),

  createTask: (payload: {
    url: string
    crawl_mode: CrawlMode
    part_index?: number
    video_options: { quality: string; audio_only: boolean; download_subtitles: boolean }
    danmaku_options: { filter_preset_id: string; generate_ass: boolean }
    auto_summarize: {
      enabled: boolean
      scope: SummaryScope
      llm_profile_id: string
      prompt_template_id: string
    }
  }) =>
    request<TaskDetail>('/tasks', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  batchCreateTasks: (payload: {
    url: string
    part_indices: number[]
    crawl_mode: CrawlMode
    video_options: { quality: string; audio_only: boolean; download_subtitles: boolean }
    danmaku_options: { filter_preset_id: string; generate_ass: boolean }
    auto_summarize: {
      enabled: boolean
      scope: SummaryScope
      llm_profile_id: string
      prompt_template_id: string
    }
  }) =>
    request<TaskDetail[]>('/tasks/batch', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  createDemoTask: () =>
    request<TaskDetail>('/tasks/demo', { method: 'POST' }),

  cancelTask: (taskId: string) =>
    request<{ ok: boolean }>(`/tasks/${taskId}/cancel`, { method: 'POST' }),

  retryTask: (taskId: string) =>
    request<TaskDetail>(`/tasks/${taskId}/retry`, { method: 'POST' }),

  deleteTask: (taskId: string, keepSummary = false) =>
    request<{ ok: boolean; mode: string; freed_bytes: number }>(
      `/tasks/${taskId}?keep_summary=${keepSummary}`,
      { method: 'DELETE' }
    ),

  // Danmaku
  getTaskDanmaku: (
    taskId: string,
    params?: {
      view?: 'cleaned' | 'blocked' | 'raw'
      page?: number
      page_size?: number
      q?: string
      category?: string
      sort_by?: 'time' | 'repeat' | 'score'
    }
  ) => {
    const qs = new URLSearchParams()
    if (params) {
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
      })
    }
    const query = qs.toString()
    return request<DanmakuQueryResponse>(`/tasks/${taskId}/danmaku${query ? `?${query}` : ''}`)
  },

  refilterTaskDanmaku: (
    taskId: string,
    payload: {
      filter_preset_id?: string
      rules_override?: FilterRulesConfig
      add_whitelist_words?: string[]
      generate_ass?: boolean
    }
  ) =>
    request<DanmakuRun>(`/tasks/${taskId}/danmaku/refilter`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Summaries
  estimateSummary: (
    taskId: string,
    payload: { scope: SummaryScope; llm_profile_id?: string; prompt_template_id: string }
  ) =>
    request<{
      estimated_prompt_tokens: number
      safe_budget_tokens: number
      strategy: 'direct' | 'map_reduce'
      chunk_count: number
      has_transcript: boolean
      has_danmaku: boolean
      has_llm_profile: boolean
    }>(`/tasks/${taskId}/summaries/estimate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  createSummary: (
    taskId: string,
    payload: { scope: SummaryScope; llm_profile_id?: string; prompt_template_id: string }
  ) =>
    request<SummaryItem>(`/tasks/${taskId}/summaries`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  cancelSummary: (summaryId: string) =>
    request<{ ok: boolean; stopped: boolean }>(`/summaries/${summaryId}/cancel`, { method: 'POST' }),

  listChatMessages: (summaryId: string) =>
    request<ChatMessageItem[]>(`/summaries/${summaryId}/messages`),

  // Filter presets & sandbox
  listFilterPresets: () => request<FilterPreset[]>('/filter-presets'),

  getBuiltinLexicon: () =>
    request<{
      ad_patterns: string[]
      low_value_templates: string[]
      toxic_keywords: string[]
      spoiler_keywords: string[]
    }>('/filter-presets/builtin-lexicon'),

  createFilterPreset: (payload: { name: string; description: string; rules_json: FilterRulesConfig }) =>
    request<FilterPreset>('/filter-presets', { method: 'POST', body: JSON.stringify(payload) }),

  updateFilterPreset: (
    id: string,
    payload: { name: string; description: string; rules_json: FilterRulesConfig }
  ) =>
    request<FilterPreset>(`/filter-presets/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),

  deleteFilterPreset: (id: string) =>
    request<{ ok: boolean }>(`/filter-presets/${id}`, { method: 'DELETE' }),

  previewFilterSandbox: (payload: {
    sample_lines: string[]
    filter_preset_id?: string
    rules_json?: FilterRulesConfig
  }) =>
    request<{ stats: any; cleaned: any[]; blocked: any[] }>('/filters/preview', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // LLM Profiles
  getProviderCatalog: () => request<LlmProviderPreset[]>('/llm-profiles/providers'),

  listLlmProfiles: () => request<LlmProfile[]>('/llm-profiles'),

  createLlmProfile: (payload: {
    name: string
    provider: 'openai_compat' | 'gemini' | 'anthropic' | 'ollama'
    provider_preset: string
    base_url: string
    api_key?: string
    model_name: string
    context_window: number
    supports_multimodal: boolean
    default_params_json?: Record<string, unknown>
    is_default: boolean
  }) =>
    request<LlmProfile>('/llm-profiles', { method: 'POST', body: JSON.stringify(payload) }),

  updateLlmProfile: (
    id: string,
    payload: {
      name: string
      provider: 'openai_compat' | 'gemini' | 'anthropic' | 'ollama'
      provider_preset: string
      base_url: string
      api_key?: string
      model_name: string
      context_window: number
      supports_multimodal: boolean
      default_params_json?: Record<string, unknown>
      is_default: boolean
    }
  ) =>
    request<LlmProfile>(`/llm-profiles/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),

  deleteLlmProfile: (id: string) =>
    request<{ ok: boolean }>(`/llm-profiles/${id}`, { method: 'DELETE' }),

  testLlmProfile: (payload: {
    profile_id?: string
    provider: 'openai_compat' | 'gemini' | 'anthropic' | 'ollama'
    base_url: string
    api_key: string
    model_name: string
    proxy_url?: string
  }) =>
    request<{ ok: boolean; ttft_ms: number | null; total_ms: number; reply_preview: string; message: string }>(
      '/llm-profiles/test',
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  // Prompt templates
  listPromptTemplates: () => request<PromptTemplate[]>('/prompt-templates'),

  createPromptTemplate: (payload: {
    name: string
    description: string
    scope: 'video' | 'danmaku' | 'combined' | 'all'
    system_prompt: string
    user_prompt_template: string
  }) =>
    request<PromptTemplate>('/prompt-templates', { method: 'POST', body: JSON.stringify(payload) }),

  updatePromptTemplate: (
    id: string,
    payload: {
      name: string
      description: string
      scope: 'video' | 'danmaku' | 'combined' | 'all'
      system_prompt: string
      user_prompt_template: string
    }
  ) =>
    request<PromptTemplate>(`/prompt-templates/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),

  deletePromptTemplate: (id: string) =>
    request<{ ok: boolean }>(`/prompt-templates/${id}`, { method: 'DELETE' }),

  // Settings
  getSettings: () => request<AppSettingsPayload>('/settings'),

  updateSettings: (payload: { system?: Record<string, unknown>; asr?: Record<string, unknown>; credentials?: Record<string, unknown> }) =>
    request<AppSettingsPayload>('/settings', { method: 'PUT', body: JSON.stringify(payload) }),

  runStorageCleanup: () =>
    request<{ removed_files: number; freed_bytes: number; disk: AppSettingsPayload['disk'] }>(
      '/settings/cleanup',
      { method: 'POST' }
    ),

  verifyBilibiliCookie: () =>
    request<{ valid: boolean; username?: string; vip_status?: boolean; message: string }>(
      '/settings/verify-bilibili-cookie',
      { method: 'POST' }
    ),
}

export function formatDuration(sec: number): string {
  const s = Math.max(0, Math.floor(sec || 0))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const r = s % 60
  if (h > 0) return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`
}

export function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  let v = bytes
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(i >= 2 ? 1 : 0)} ${units[i]}`
}

export function crawlModeLabel(mode: CrawlMode): string {
  if (mode === 'danmaku_only') return '仅弹幕'
  if (mode === 'video_only') return '仅视频'
  return '视频 + 弹幕'
}

export function platformLabel(platform: string): string {
  const map: Record<string, string> = {
    bilibili: 'Bilibili',
    youtube: 'YouTube',
    acfun: 'AcFun',
    niconico: 'Niconico',
    generic: '通用站点',
  }
  return map[platform] || platform
}

export function parseTimecodeToSeconds(tc: string): number {
  const parts = tc.split(':').map((x) => parseInt(x, 10))
  if (parts.some((n) => Number.isNaN(n))) return 0
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2]
  if (parts.length === 2) return parts[0] * 60 + parts[1]
  return 0
}
