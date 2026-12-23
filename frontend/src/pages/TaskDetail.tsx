import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  Check,
  ChevronDown,
  Download,
  ExternalLink,
  Filter,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Terminal,
  XCircle,
} from 'lucide-react'
import { api, crawlModeLabel, formatDuration, platformLabel } from '../api/client'
import type {
  BlockedDanmakuItem,
  CleanedDanmakuItem,
  DanmakuQueryResponse,
  FilterPreset,
  TaskDetail,
} from '../api/types'
import { DanmakuVideoPlayer } from '../components/DanmakuVideoPlayer'
import { DensityChart } from '../components/DensityChart'
import { FilterFunnel } from '../components/FilterFunnel'
import { SummaryPanel } from '../components/SummaryPanel'
import { useTaskEvents } from '../hooks/useTaskEvents'
import { StatusBadge } from './Workbench'

export function TaskDetail() {
  const { id } = useParams<{ id: string }>()
  const [task, setTask] = useState<TaskDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  // Danmaku data
  const [dmTab, setDmTab] = useState<'funnel' | 'cleaned' | 'blocked'>('funnel')
  const [cleanedResp, setCleanedResp] = useState<DanmakuQueryResponse | null>(null)
  const [blockedResp, setBlockedResp] = useState<DanmakuQueryResponse | null>(null)
  const [dmSearch, setDmSearch] = useState('')
  const [dmSort, setDmSort] = useState<'time' | 'repeat' | 'score'>('time')
  const [blockedCategory, setBlockedCategory] = useState('')

  // Refilter & Export & Logs UI
  const [presets, setPresets] = useState<FilterPreset[]>([])
  const [refilterOpen, setRefilterOpen] = useState(false)
  const [refilterPresetId, setRefilterPresetId] = useState('preset_standard')
  const [refiltering, setRefiltering] = useState(false)
  const [exportOpen, setExportOpen] = useState(false)
  const [logsOpen, setLogsOpen] = useState(false)
  const [toast, setToast] = useState('')

  // Shared player seek state
  const [seekReq, setSeekReq] = useState<{ sec: number; nonce: number } | null>(null)

  const handleSeek = useCallback((sec: number) => {
    setSeekReq({ sec, nonce: Date.now() })
  }, [])

  const showToast = (msg: string) => {
    setToast(msg)
    setTimeout(() => setToast(''), 3200)
  }

  const fetchTask = useCallback(async () => {
    if (!id) return
    try {
      const data = await api.getTask(id)
      setTask(data)
      if (data.latest_danmaku_run?.preset_id) {
        setRefilterPresetId(data.latest_danmaku_run.preset_id)
      }
      setError('')
    } catch (err: any) {
      setError(err.message || '加载任务失败')
    } finally {
      setLoading(false)
    }
  }, [id])

  const fetchDanmaku = useCallback(async () => {
    if (!id) return
    try {
      const [cRes, bRes] = await Promise.all([
        api.getTaskDanmaku(id, { view: 'cleaned', page: 1, page_size: 200, q: dmSearch, sort_by: dmSort }),
        api.getTaskDanmaku(id, { view: 'blocked', page: 1, page_size: 120, q: dmSearch, category: blockedCategory }),
      ])
      setCleanedResp(cRes)
      setBlockedResp(bRes)
    } catch {
      // ignore when task has no danmaku yet
    }
  }, [id, dmSearch, dmSort, blockedCategory])

  useEffect(() => {
    fetchTask()
    api.listFilterPresets().then(setPresets).catch(() => {})
  }, [fetchTask])

  useEffect(() => {
    if (task && (task.latest_danmaku_run || task.status === 'completed')) {
      fetchDanmaku()
    }
  }, [task?.latest_danmaku_run?.id, task?.status, fetchDanmaku])

  const isRunning = task ? !['completed', 'failed', 'cancelled'].includes(task.status) : false

  useTaskEvents(id, isRunning, {
    onProgress: (ev) => {
      setTask((prev) =>
        prev
          ? {
              ...prev,
              status: ev.status,
              progress: ev.progress,
              stage_label: ev.stage_label,
              title: ev.title || prev.title,
            }
          : prev
      )
    },
    onDone: () => {
      fetchTask()
      fetchDanmaku()
    },
    onError: () => {
      fetchTask()
    },
  })

  const handleRefilter = async (extraWhitelist?: string[]) => {
    if (!id) return
    setRefiltering(true)
    try {
      const updated = await api.refilterTaskDanmaku(id, {
        filter_preset_id: refilterPresetId,
        add_whitelist_words: extraWhitelist || [],
        generate_ass: true,
      })
      setRefilterOpen(false)
      await fetchTask()
      await fetchDanmaku()
      showToast(
        `离线重洗完成：保留 ${updated.cleaned_count} 条有效弹幕（压缩 ${(updated.filter_stats.reduction_ratio * 100).toFixed(1)}%）`
      )
    } catch (err: any) {
      showToast(err.message || '重新清洗失败')
    } finally {
      setRefiltering(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24 text-sm text-slate-500 gap-2">
        <Loader2 className="h-4 w-4 animate-spin text-sky-600" />
        正在加载任务分析工作台...
      </div>
    )
  }

  if (error || !task) {
    return (
      <div className="mx-auto max-w-lg rounded-lg border border-rose-200 bg-rose-50 p-6 text-center">
        <AlertCircle className="mx-auto h-8 w-8 text-rose-500 mb-2" />
        <p className="text-sm font-medium text-rose-800">{error || '任务不存在'}</p>
        <Link to="/" className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-sky-700 underline">
          返回工作台
        </Link>
      </div>
    )
  }

  const latestRun = task.latest_danmaku_run
  const cleanedItems = (cleanedResp?.items || []) as CleanedDanmakuItem[]
  const blockedItems = (blockedResp?.items || []) as BlockedDanmakuItem[]

  return (
    <div className="space-y-4">
      {toast && (
        <div
          role="status"
          className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-md bg-slate-900 px-4 py-2.5 text-xs font-medium text-white shadow-lg"
        >
          <Check className="h-3.5 w-3.5 text-emerald-400" />
          {toast}
        </div>
      )}

      {/* Compact Task Header Bar */}
      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <Link
                to="/"
                className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-900"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                返回
              </Link>
              <span className="text-slate-300">|</span>
              <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[11px] font-medium text-white">
                {platformLabel(task.platform)}
              </span>
              <span className="rounded bg-sky-50 border border-sky-200 px-1.5 py-0.5 text-[11px] font-medium text-sky-700">
                {crawlModeLabel(task.crawl_mode)}
              </span>
              <StatusBadge status={task.status} />
              <span className="font-mono-code text-xs text-slate-500 tabular-nums">
                {formatDuration(task.duration_sec)}
              </span>
              {task.author && <span className="text-xs text-slate-500">UP: {task.author}</span>}
              <a
                href={task.source_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-0.5 text-xs text-sky-700 hover:underline"
              >
                原视频
                <ExternalLink className="h-3 w-3" />
              </a>
            </div>

            <h1 className="text-base sm:text-lg font-semibold text-slate-900 leading-snug">
              {task.title}
            </h1>

            {latestRun && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 font-mono-code tabular-nums">
                <span>
                  原始弹幕 <strong className="text-slate-900">{latestRun.raw_count.toLocaleString()}</strong>
                </span>
                <span>→</span>
                <span>
                  清洗后 <strong className="text-emerald-700">{latestRun.cleaned_count.toLocaleString()}</strong>
                </span>
                <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-emerald-700 border border-emerald-200">
                  去噪压缩 {(latestRun.filter_stats.reduction_ratio * 100).toFixed(1)}%
                </span>
                <span className="text-slate-500">
                  省 ~{(latestRun.filter_stats.estimated_token_saved || 0).toLocaleString()} Tokens
                </span>
              </div>
            )}
          </div>

          {/* Right Header Actions */}
          <div className="flex flex-wrap items-center gap-2">
            {isRunning && (
              <button
                type="button"
                onClick={async () => {
                  await api.cancelTask(task.id)
                  await fetchTask()
                }}
                className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100"
              >
                <XCircle className="h-3.5 w-3.5" />
                取消任务
              </button>
            )}

            {(task.status === 'failed' || task.status === 'cancelled') && (
              <button
                type="button"
                onClick={async () => {
                  await api.retryTask(task.id)
                  await fetchTask()
                }}
                className="inline-flex items-center gap-1 rounded-md bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-700"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                断点重试
              </button>
            )}

            {latestRun && (
              <button
                type="button"
                onClick={() => setRefilterOpen((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <SlidersHorizontal className="h-3.5 w-3.5 text-sky-600" />
                调整规则重洗
              </button>
            )}

            <button
              type="button"
              onClick={() => setLogsOpen((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium ${
                logsOpen
                  ? 'border-slate-900 bg-slate-900 text-white'
                  : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              <Terminal className="h-3.5 w-3.5" />
              诊断日志 ({task.logs.length})
            </button>

            <div className="relative">
              <button
                type="button"
                onClick={() => setExportOpen((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5" />
                导出
                <ChevronDown className="h-3.5 w-3.5" />
              </button>
              {exportOpen && (
                <>
                  <div className="fixed inset-0 z-10" onClick={() => setExportOpen(false)} />
                  <div className="absolute right-0 z-20 mt-1.5 w-52 rounded-md border border-slate-200 bg-white py-1 shadow-lg text-xs">
                    {[
                      { fmt: 'md', label: 'AI 总结报告 (.md)' },
                      { fmt: 'json', label: '结构化数据包 (.json)' },
                      { fmt: 'csv', label: '清洗弹幕表格 (.csv)', disabled: !latestRun },
                      { fmt: 'ass', label: '播放器弹幕字幕 (.ass)', disabled: !latestRun },
                      { fmt: 'mp4', label: '本地视频文件 (.mp4)', disabled: !task.media_asset?.has_video },
                    ].map((opt) => (
                      <a
                        key={opt.fmt}
                        href={opt.disabled ? undefined : `/api/v1/tasks/${task.id}/export?format=${opt.fmt}`}
                        onClick={() => setExportOpen(false)}
                        className={`block px-3 py-2 ${
                          opt.disabled
                            ? 'text-slate-300 pointer-events-none'
                            : 'text-slate-700 hover:bg-slate-50'
                        }`}
                      >
                        {opt.label}
                      </a>
                    ))}
                    <div className="border-t border-slate-100 px-3 py-1.5 text-[10px] text-slate-400">
                      仅供个人学习研究，请尊重原作者版权
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>

        {/* Live Progress Bar when running */}
        {isRunning && (
          <div className="mt-3 pt-3 border-t border-slate-100">
            <div className="flex items-center justify-between text-xs mb-1.5">
              <span className="inline-flex items-center gap-1.5 text-sky-700 font-medium">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                {task.stage_label}
              </span>
              <span className="font-mono-code tabular-nums text-slate-600">{task.progress}%</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full rounded-full bg-sky-500 transition-all duration-300"
                style={{ width: `${task.progress}%` }}
              />
            </div>
          </div>
        )}

        {/* Friendly Error Banner */}
        {task.error_message && (
          <div className="mt-3 flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2.5 text-xs text-rose-800">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <div>
              <div className="font-medium">{task.error_message}</div>
              {task.logs.find((l) => l.advice)?.advice && (
                <div className="mt-0.5 text-rose-700">
                  排查建议：{task.logs.find((l) => l.advice)?.advice}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Inline Offline Refilter Bar */}
        {refilterOpen && (
          <div className="mt-3 flex flex-wrap items-center gap-3 rounded-md border border-sky-200 bg-sky-50/70 px-3.5 py-2.5 text-xs">
            <Filter className="h-4 w-4 text-sky-700 shrink-0" />
            <span className="font-medium text-sky-900">离线重洗原始弹幕（毫秒级，不重复请求原站）：</span>
            <select
              value={refilterPresetId}
              onChange={(e) => setRefilterPresetId(e.target.value)}
              className="rounded border border-sky-300 bg-white px-2.5 py-1 text-xs text-slate-800"
            >
              {presets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={refiltering}
              onClick={() => handleRefilter()}
              className="inline-flex items-center gap-1 rounded bg-sky-600 px-3 py-1 font-medium text-white hover:bg-sky-700 disabled:opacity-50"
            >
              {refiltering && <Loader2 className="h-3 w-3 animate-spin" />}
              立即执行重洗
            </button>
          </div>
        )}

        {/* Collapsible Diagnostic Logs */}
        {logsOpen && (
          <div className="mt-3 rounded-md border border-slate-200 bg-slate-950 p-3 text-xs text-slate-200 font-mono-code max-h-52 overflow-y-auto space-y-1.5">
            {task.logs.length === 0 ? (
              <div className="text-slate-500">暂无日志</div>
            ) : (
              task.logs.map((lg) => (
                <div key={lg.id} className="leading-relaxed">
                  <span className="text-slate-500">[{lg.stage}]</span>{' '}
                  <span
                    className={
                      lg.level === 'error'
                        ? 'text-rose-400'
                        : lg.level === 'warn'
                        ? 'text-amber-300'
                        : 'text-slate-200'
                    }
                  >
                    {lg.message}
                  </span>
                  {lg.advice && <div className="pl-4 text-sky-300">↳ 建议: {lg.advice}</div>}
                </div>
              ))
            )}
          </div>
        )}
      </div>

      {/* Two-Column Split Analysis Workbench (Design Doc Section 4.2) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 items-start">
        {/* Left Column: Player + Density Curve + Filter Funnel / Danmaku Inspector */}
        <div className="space-y-4 lg:col-span-5">
          <DanmakuVideoPlayer
            taskId={task.id}
            hasVideo={Boolean(task.media_asset?.has_video)}
            hasAudio={Boolean(task.media_asset?.has_audio)}
            durationSec={task.duration_sec}
            danmaku={cleanedItems}
            seekRequest={seekReq}
          />

          <DensityChart
            buckets={cleanedResp?.density_buckets || []}
            highlights={cleanedResp?.highlights || []}
            onSeek={handleSeek}
          />

          {/* Danmaku Inspection Tabs */}
          {latestRun && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
              <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-3 pt-2.5 pb-2">
                <div className="flex gap-1" role="tablist">
                  {[
                    { id: 'funnel', label: '清洗报告' },
                    { id: 'cleaned', label: `有效弹幕 (${latestRun.cleaned_count})` },
                    { id: 'blocked', label: `拦截样本 (${blockedResp?.total || 0})` },
                  ].map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      role="tab"
                      aria-selected={dmTab === tab.id}
                      onClick={() => setDmTab(tab.id as any)}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                        dmTab === tab.id
                          ? 'bg-white text-slate-900 shadow-xs border border-slate-200'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="p-4">
                {dmTab === 'funnel' && <FilterFunnel stats={latestRun.filter_stats} />}

                {dmTab === 'cleaned' && (
                  <div className="space-y-3">
                    <div className="flex gap-2">
                      <div className="relative flex-1">
                        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                        <input
                          type="search"
                          value={dmSearch}
                          onChange={(e) => setDmSearch(e.target.value)}
                          placeholder="搜索有效弹幕关键词..."
                          className="w-full rounded-md border border-slate-200 pl-8 pr-2.5 py-1.5 text-xs focus:border-sky-500 focus:outline-none"
                        />
                      </div>
                      <select
                        value={dmSort}
                        onChange={(e) => setDmSort(e.target.value as any)}
                        className="rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs text-slate-700"
                      >
                        <option value="time">按时间排序</option>
                        <option value="repeat">按复读热度排序</option>
                        <option value="score">按信息密度排序</option>
                      </select>
                    </div>

                    <ul className="max-h-80 overflow-y-auto divide-y divide-slate-100 text-xs">
                      {cleanedItems.map((dm, idx) => (
                        <li key={`${dm.time_sec}-${idx}`} className="flex items-start gap-2.5 py-2">
                          <button
                            type="button"
                            onClick={() => handleSeek(dm.time_sec)}
                            className="shrink-0 font-mono-code tabular-nums text-[11px] text-sky-700 hover:underline pt-0.5"
                          >
                            {formatDuration(dm.time_sec)}
                          </button>
                          <div className="min-w-0 flex-1 text-slate-800 break-words">
                            {dm.text}
                          </div>
                          {dm.repeat_count > 1 && (
                            <span className="shrink-0 rounded bg-amber-50 border border-amber-200 px-1.5 py-0.5 font-mono-code text-[11px] font-semibold text-amber-800">
                              x{dm.repeat_count}
                            </span>
                          )}
                        </li>
                      ))}
                      {cleanedItems.length === 0 && (
                        <li className="py-8 text-center text-slate-400">没有匹配的有效弹幕</li>
                      )}
                    </ul>
                  </div>
                )}

                {dmTab === 'blocked' && (
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="text-slate-500">
                        抽查被拦截的样本，若发现误杀可一键加入白名单并离线重洗
                      </span>
                      <select
                        value={blockedCategory}
                        onChange={(e) => setBlockedCategory(e.target.value)}
                        className="rounded border border-slate-200 bg-white px-2 py-1 text-xs"
                      >
                        <option value="">全部拦截原因</option>
                        <option value="spam_ad_blocked">广告引流</option>
                        <option value="low_value_template_blocked">打卡灌水</option>
                        <option value="same_user_flood_blocked">同人刷屏</option>
                        <option value="invalid_char_blocked">无效字符</option>
                        <option value="toxic_or_spoiler_blocked">敏感/剧透</option>
                        <option value="info_density_blocked">乱码/低密度</option>
                      </select>
                    </div>

                    <ul className="max-h-80 overflow-y-auto divide-y divide-slate-100 text-xs">
                      {blockedItems.map((item, idx) => (
                        <li key={idx} className="flex items-start justify-between gap-2 py-2">
                          <div className="min-w-0 flex-1">
                            <div className="text-slate-700 line-through decoration-rose-300 break-words">
                              {item.text}
                            </div>
                            <div className="mt-0.5 text-[11px] text-rose-600">{item.reason}</div>
                          </div>
                          <button
                            type="button"
                            disabled={refiltering}
                            onClick={() => handleRefilter([item.text.slice(0, 16)])}
                            className="shrink-0 inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-[11px] text-slate-600 hover:bg-slate-50 hover:text-sky-700"
                            title="将该词条加入白名单并立即离线重洗"
                          >
                            <ShieldCheck className="h-3 w-3" />
                            加白重洗
                          </button>
                        </li>
                      ))}
                      {blockedItems.length === 0 && (
                        <li className="py-8 text-center text-slate-400">暂无拦截样本</li>
                      )}
                    </ul>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Right Column: AI Synthesis & Interactive Q&A */}
        <div className="lg:col-span-7">
          <SummaryPanel
            taskId={task.id}
            crawlMode={task.crawl_mode}
            summaries={task.summaries}
            onSummariesUpdated={fetchTask}
            onSeek={handleSeek}
          />
        </div>
      </div>
    </div>
  )
}
