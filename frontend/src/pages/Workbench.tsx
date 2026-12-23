import React, { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Clock,
  Film,
  Layers,
  Link2,
  Loader2,
  MessageSquareText,
  Play,
  Search,
  Sparkles,
  Tv,
} from 'lucide-react'
import { api, crawlModeLabel, formatDuration, platformLabel } from '../api/client'
import type {
  CrawlMode,
  FilterPreset,
  ProbeResponse,
  PromptTemplate,
  SummaryScope,
  TaskListItem,
} from '../api/types'
import { useLlm } from '../hooks/useLlmContext'

const MODE_OPTIONS: { id: CrawlMode; title: string; desc: string; icon: React.ComponentType<any> }[] = [
  {
    id: 'danmaku_only',
    title: '仅爬取弹幕',
    desc: '极速抓全量弹幕并四级去噪，几乎不占磁盘',
    icon: MessageSquareText,
  },
  {
    id: 'video_only',
    title: '仅爬取视频',
    desc: '下载视频/轻量化音轨与平台字幕，适合网课存档',
    icon: Film,
  },
  {
    id: 'both',
    title: '视频 + 弹幕同爬',
    desc: '视弹时间轴对齐 + ASS 弹幕字幕 + 双视角融合总结',
    icon: Tv,
  },
]

export function Workbench() {
  const navigate = useNavigate()
  const { defaultProfile, openQuickDrawer } = useLlm()

  const [url, setUrl] = useState('')
  const [probing, setProbing] = useState(false)
  const [probeError, setProbeError] = useState('')
  const [probeData, setProbeData] = useState<ProbeResponse | null>(null)
  const [selectedParts, setSelectedParts] = useState<number[]>([1])

  const [crawlMode, setCrawlMode] = useState<CrawlMode>('both')
  const [filterPresetId, setFilterPresetId] = useState('preset_standard')
  const [autoSummarize, setAutoSummarize] = useState(false)
  const [showAdvanced, setShowAdvanced] = useState(false)

  // Advanced options
  const [quality, setQuality] = useState('720p')
  const [audioOnly, setAudioOnly] = useState(false)
  const [downloadSubtitles, setDownloadSubtitles] = useState(true)
  const [generateAss, setGenerateAss] = useState(true)
  const [summaryScope, setSummaryScope] = useState<SummaryScope>('combined')
  const [promptTemplateId, setPromptTemplateId] = useState('tpl_general')

  const [presets, setPresets] = useState<FilterPreset[]>([])
  const [templates, setTemplates] = useState<PromptTemplate[]>([])
  const [recentTasks, setRecentTasks] = useState<TaskListItem[]>([])
  const [submitting, setSubmitting] = useState(false)
  const [demoLoading, setDemoLoading] = useState(false)

  const loadTasks = async () => {
    try {
      const res = await api.listTasks({ page: 1, page_size: 8 })
      setRecentTasks(res.items)
    } catch {
      // ignore initial transient error
    }
  }

  useEffect(() => {
    api.listFilterPresets().then(setPresets).catch(() => {})
    api.listPromptTemplates().then(setTemplates).catch(() => {})
    loadTasks()
    const timer = setInterval(loadTasks, 4000)
    return () => clearInterval(timer)
  }, [])

  // Sync default summary scope with selected crawl mode
  useEffect(() => {
    if (crawlMode === 'danmaku_only') setSummaryScope('danmaku')
    else if (crawlMode === 'video_only') setSummaryScope('video')
    else setSummaryScope('combined')
  }, [crawlMode])

  const handleProbe = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if (!url.trim()) return
    setProbing(true)
    setProbeError('')
    setProbeData(null)
    try {
      const res = await api.probeUrl(url.trim())
      setProbeData(res)
      if (res.parts.length > 0) {
        setSelectedParts([res.parts[0].page])
      } else {
        setSelectedParts([1])
      }
      if (!res.supports_danmaku && crawlMode === 'danmaku_only') {
        setCrawlMode('video_only')
      }
    } catch (err: any) {
      setProbeError(err.message || '预解析失败，请检查链接格式')
    } finally {
      setProbing(false)
    }
  }

  const handleSubmit = async () => {
    if (!url.trim()) {
      setProbeError('请先粘贴 Bilibili、YouTube、AcFun 等视频链接')
      return
    }
    if (autoSummarize && !defaultProfile) {
      openQuickDrawer()
      return
    }

    setSubmitting(true)
    setProbeError('')
    try {
      const payload = {
        url: probeData?.source_url || url.trim(),
        crawl_mode: crawlMode,
        video_options: {
          quality,
          audio_only: audioOnly,
          download_subtitles: downloadSubtitles,
        },
        danmaku_options: {
          filter_preset_id: filterPresetId,
          generate_ass: generateAss,
        },
        auto_summarize: {
          enabled: autoSummarize,
          scope: summaryScope,
          llm_profile_id: defaultProfile?.id || 'default',
          prompt_template_id: promptTemplateId,
        },
      }

      if (probeData && probeData.parts.length > 1 && selectedParts.length > 1) {
        const createdList = await api.batchCreateTasks({
          ...payload,
          part_indices: selectedParts,
        })
        if (createdList[0]) {
          navigate(`/tasks/${createdList[0].id}`)
        }
      } else {
        const created = await api.createTask({
          ...payload,
          part_index: selectedParts[0] || 1,
        })
        navigate(`/tasks/${created.id}`)
      }
    } catch (err: any) {
      setProbeError(err.message || '任务创建失败')
    } finally {
      setSubmitting(false)
    }
  }

  const handleCreateDemo = async () => {
    setDemoLoading(true)
    try {
      const demo = await api.createDemoTask()
      navigate(`/tasks/${demo.id}`)
    } catch (err: any) {
      setProbeError(err.message || '无法加载演示任务')
    } finally {
      setDemoLoading(false)
    }
  }

  const togglePart = (page: number) => {
    setSelectedParts((prev) =>
      prev.includes(page) ? (prev.length > 1 ? prev.filter((p) => p !== page) : prev) : [...prev, page].sort((a, b) => a - b)
    )
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {/* Main Capture Console */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 sm:p-6">
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-900">
              粘贴视频链接，一键采集清洗与智能总结
            </h1>
            <p className="mt-0.5 text-xs text-slate-500">
              支持 Bilibili（含多 P / 番剧）、YouTube、AcFun 及 yt-dlp 覆盖站点；公开视频无需配置 Cookie 即开即用
            </p>
          </div>
          <button
            type="button"
            onClick={handleCreateDemo}
            disabled={demoLoading}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
          >
            {demoLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5 text-sky-600" />}
            体验离线演示任务
          </button>
        </div>

        {/* Step 1: URL Input + Probe */}
        <form onSubmit={handleProbe} className="flex flex-col gap-2 sm:flex-row">
          <div className="relative flex-1">
            <Link2 className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="粘贴链接或 B站 BV 号，例如 https://www.bilibili.com/video/BV1..."
              aria-label="视频链接输入"
              className="w-full rounded-md border border-slate-300 bg-white py-2.5 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
            />
          </div>
          <button
            type="submit"
            disabled={probing || !url.trim()}
            className="inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-slate-50 px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50 shrink-0"
          >
            {probing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
            预解析
          </button>
        </form>

        {probeError && (
          <div className="mt-3 flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{probeError}</span>
          </div>
        )}

        {/* Probe Result Card */}
        {probeData && (
          <div className="mt-4 rounded-md border border-slate-200 bg-slate-50/70 p-3.5">
            <div className="flex flex-col gap-3 sm:flex-row">
              {probeData.cover_url && (
                <img
                  src={probeData.cover_url}
                  alt={probeData.title}
                  referrerPolicy="no-referrer"
                  className="h-24 w-40 rounded object-cover border border-slate-200 bg-slate-200 shrink-0"
                />
              )}
              <div className="min-w-0 flex-1 space-y-1.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[11px] font-medium text-white">
                    {platformLabel(probeData.platform)}
                  </span>
                  <span className="font-mono-code text-xs text-slate-500 tabular-nums">
                    {formatDuration(probeData.duration_sec)}
                  </span>
                  {probeData.supports_danmaku ? (
                    <span className="rounded bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 text-[11px] text-emerald-700">
                      支持弹幕
                      {probeData.estimated_danmaku_count !== null
                        ? ` · 约 ${probeData.estimated_danmaku_count.toLocaleString()} 条`
                        : ''}
                    </span>
                  ) : (
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">
                      仅视频/字幕模式
                    </span>
                  )}
                  {probeData.available_subtitles.length > 0 && (
                    <span className="rounded bg-sky-50 border border-sky-200 px-1.5 py-0.5 text-[11px] text-sky-700">
                      含平台字幕 ({probeData.available_subtitles.slice(0, 3).join(', ')})
                    </span>
                  )}
                </div>
                <h2 className="text-sm font-semibold text-slate-900 line-clamp-2">{probeData.title}</h2>
                <div className="text-xs text-slate-500">UP 主 / 频道：{probeData.author || '未知'}</div>
              </div>
            </div>

            {probeData.duplicate_task && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                <span>
                  命中本地历史缓存：该视频曾以「{crawlModeLabel(probeData.duplicate_task.crawl_mode)}」采集完成，可直接复用或重新抓取。
                </span>
                <Link
                  to={`/tasks/${probeData.duplicate_task.task_id}`}
                  className="inline-flex items-center gap-1 font-medium text-amber-900 underline"
                >
                  直接查看已有结果
                  <ArrowRight className="h-3 w-3" />
                </Link>
              </div>
            )}

            {probeData.parts.length > 1 && (
              <div className="mt-3 border-t border-slate-200 pt-2.5">
                <div className="flex items-center justify-between text-xs mb-1.5">
                  <span className="font-medium text-slate-700 inline-flex items-center gap-1">
                    <Layers className="h-3.5 w-3.5 text-sky-600" />
                    检测到多 P 分集（已选 {selectedParts.length} / {probeData.parts.length}，多选将批量入队）
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      setSelectedParts(
                        selectedParts.length === probeData.parts.length
                          ? [probeData.parts[0].page]
                          : probeData.parts.slice(0, 15).map((p) => p.page)
                      )
                    }
                    className="text-sky-700 hover:underline"
                  >
                    {selectedParts.length === probeData.parts.length ? '仅选 P1' : '选择前 15 P'}
                  </button>
                </div>
                <div className="flex max-h-24 flex-wrap gap-1.5 overflow-y-auto">
                  {probeData.parts.map((pt) => {
                    const active = selectedParts.includes(pt.page)
                    return (
                      <button
                        key={pt.page}
                        type="button"
                        onClick={() => togglePart(pt.page)}
                        className={`rounded border px-2 py-1 text-xs transition-colors ${
                          active
                            ? 'border-sky-500 bg-sky-50 text-sky-800 font-medium'
                            : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                        }`}
                      >
                        P{pt.page} {pt.title.slice(0, 18)}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Step 2: 3 Crawl Mode Capsules */}
        <div className="mt-5">
          <div className="text-xs font-medium text-slate-700 mb-2">选择采集模式</div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            {MODE_OPTIONS.map((m) => {
              const Icon = m.icon
              const selected = crawlMode === m.id
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setCrawlMode(m.id)}
                  className={`flex items-start gap-2.5 rounded-lg border p-3 text-left transition-colors ${
                    selected
                      ? 'border-sky-600 bg-sky-50/60 ring-1 ring-sky-600/20'
                      : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/50'
                  }`}
                >
                  <span
                    className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md ${
                      selected ? 'bg-sky-600 text-white' : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                  </span>
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-slate-900">{m.title}</div>
                    <div className="mt-0.5 text-[11px] leading-snug text-slate-500">{m.desc}</div>
                  </div>
                </button>
              )
            })}
          </div>
        </div>

        {/* Step 3: Filter Preset + Auto Summarize + Start Action */}
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
          <div className="flex flex-wrap items-center gap-3">
            {crawlMode !== 'video_only' && (
              <div className="flex items-center gap-2">
                <label htmlFor="wb-preset" className="text-xs font-medium text-slate-600">
                  弹幕过滤档位
                </label>
                <select
                  id="wb-preset"
                  value={filterPresetId}
                  onChange={(e) => setFilterPresetId(e.target.value)}
                  className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-sky-500 focus:outline-none"
                >
                  {presets.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={autoSummarize}
                onChange={(e) => {
                  const checked = e.target.checked
                  if (checked && !defaultProfile) {
                    openQuickDrawer()
                  }
                  setAutoSummarize(checked)
                }}
                className="h-4 w-4 rounded border-slate-300 text-sky-600 focus:ring-sky-500"
              />
              <Sparkles className="h-3.5 w-3.5 text-sky-600" />
              完成后自动 AI 总结
            </label>

            <button
              type="button"
              onClick={() => setShowAdvanced((v) => !v)}
              className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800"
            >
              进阶参数
              {showAdvanced ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
          </div>

          <button
            type="button"
            onClick={handleSubmit}
            disabled={submitting || !url.trim()}
            className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-5 py-2 text-sm font-medium text-white hover:bg-sky-700 disabled:opacity-50"
          >
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4 fill-current" />}
            开始采集任务
          </button>
        </div>

        {/* Collapsible Advanced Panel */}
        {showAdvanced && (
          <div className="mt-4 grid grid-cols-1 gap-4 rounded-md border border-slate-200 bg-slate-50/80 p-4 text-xs sm:grid-cols-3">
            {crawlMode !== 'danmaku_only' && (
              <div className="space-y-2">
                <div className="font-semibold text-slate-800">视频与字幕策略</div>
                <div>
                  <label className="block text-slate-600 mb-1">目标画质</label>
                  <select
                    value={quality}
                    onChange={(e) => setQuality(e.target.value)}
                    disabled={audioOnly}
                    className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 disabled:opacity-50"
                  >
                    {(probeData?.available_qualities || ['1080p', '720p', '480p']).map((q) => (
                      <option key={q} value={q}>
                        {q}
                      </option>
                    ))}
                  </select>
                </div>
                <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={audioOnly}
                    onChange={(e) => setAudioOnly(e.target.checked)}
                    className="rounded border-slate-300 text-sky-600"
                  />
                  仅提取音轨与字幕（用于总结，省 90% 空间）
                </label>
                <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={downloadSubtitles}
                    onChange={(e) => setDownloadSubtitles(e.target.checked)}
                    className="rounded border-slate-300 text-sky-600"
                  />
                  优先提取平台 CC / AI 字幕
                </label>
              </div>
            )}

            {crawlMode !== 'video_only' && (
              <div className="space-y-2">
                <div className="font-semibold text-slate-800">弹幕导出产物</div>
                <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={generateAss}
                    onChange={(e) => setGenerateAss(e.target.checked)}
                    className="rounded border-slate-300 text-sky-600"
                  />
                  同步生成 ASS 弹幕字幕（支持 VLC / IINA 挂载）
                </label>
                <p className="text-[11px] text-slate-500 leading-relaxed">
                  原始全量弹幕将只读落盘为 raw_danmaku.json，后续可随时在任务页调整规则秒级离线重洗。
                </p>
              </div>
            )}

            <div className="space-y-2">
              <div className="font-semibold text-slate-800">自动总结偏好</div>
              <div>
                <label className="block text-slate-600 mb-1">总结视角</label>
                <select
                  value={summaryScope}
                  onChange={(e) => setSummaryScope(e.target.value as SummaryScope)}
                  className="w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                >
                  <option value="combined">视弹融合深度总结</option>
                  <option value="video">仅视频内容总结</option>
                  <option value="danmaku">仅弹幕舆情总结</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-600 mb-1">Prompt 场景模板</label>
                <select
                  value={promptTemplateId}
                  onChange={(e) => setPromptTemplateId(e.target.value)}
                  className="w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                >
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Recent Tasks Feed */}
      <section className="rounded-lg border border-slate-200 bg-white overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-slate-900">最近任务</h2>
          <Link to="/library" className="text-xs font-medium text-sky-700 hover:underline">
            进入历史资源库
          </Link>
        </div>

        {recentTasks.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <p className="text-sm font-medium text-slate-700">还没有采集记录</p>
            <p className="mt-1 text-xs text-slate-500">
              在上方粘贴任意视频链接开始，或点击「体验离线演示任务」直接查看弹幕清洗漏斗、高能曲线与报告交互。
            </p>
          </div>
        ) : (
          <ul role="list" className="divide-y divide-slate-100">
            {recentTasks.map((t) => {
              const isRunning = !['completed', 'failed', 'cancelled'].includes(t.status)
              const ratio =
                t.raw_danmaku_count > 0
                  ? Math.round((1 - t.cleaned_danmaku_count / t.raw_danmaku_count) * 100)
                  : null
              return (
                <li key={t.id}>
                  <Link
                    to={`/tasks/${t.id}`}
                    className="flex flex-col gap-2 px-5 py-3.5 hover:bg-slate-50/90 transition-colors sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-700">
                          {platformLabel(t.platform)}
                        </span>
                        <span className="rounded bg-sky-50 px-1.5 py-0.5 text-[11px] font-medium text-sky-700">
                          {crawlModeLabel(t.crawl_mode)}
                        </span>
                        <span className="text-sm font-medium text-slate-900 truncate">{t.title}</span>
                      </div>

                      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
                        <span className="inline-flex items-center gap-1 font-mono-code tabular-nums">
                          <Clock className="h-3 w-3" />
                          {formatDuration(t.duration_sec)}
                        </span>
                        {t.raw_danmaku_count > 0 && (
                          <span className="font-mono-code tabular-nums">
                            弹幕 {t.raw_danmaku_count.toLocaleString()} → {t.cleaned_danmaku_count.toLocaleString()}
                            {ratio !== null ? ` (去噪 ${ratio}%)` : ''}
                          </span>
                        )}
                        {t.summaries_count > 0 && (
                          <span className="text-emerald-700">已生成 {t.summaries_count} 份总结</span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-3 shrink-0">
                      {isRunning ? (
                        <div className="w-36">
                          <div className="flex justify-between text-[11px] text-sky-700 mb-1">
                            <span className="truncate max-w-[100px]">{t.stage_label}</span>
                            <span className="font-mono-code tabular-nums">{t.progress}%</span>
                          </div>
                          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                            <div
                              className="h-full rounded-full bg-sky-500 transition-all"
                              style={{ width: `${t.progress}%` }}
                            />
                          </div>
                        </div>
                      ) : (
                        <StatusBadge status={t.status} />
                      )}
                      <ArrowRight className="h-4 w-4 text-slate-400" />
                    </div>
                  </Link>
                </li>
              )
            })}
          </ul>
        )}
      </section>
    </div>
  )
}

export function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, { label: string; cls: string }> = {
    completed: { label: '已完成', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
    failed: { label: '失败', cls: 'bg-rose-50 text-rose-700 border-rose-200' },
    cancelled: { label: '已取消', cls: 'bg-slate-100 text-slate-600 border-slate-200' },
    queued: { label: '排队中', cls: 'bg-slate-100 text-slate-700 border-slate-200' },
  }
  const conf = styles[status] || { label: '处理中', cls: 'bg-sky-50 text-sky-700 border-sky-200' }
  return (
    <span className={`inline-flex rounded-md border px-2 py-0.5 text-xs font-medium ${conf.cls}`}>
      {conf.label}
    </span>
  )
}
