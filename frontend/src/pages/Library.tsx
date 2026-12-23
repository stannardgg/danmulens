import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Check,
  Eraser,
  ExternalLink,
  HardDrive,
  Search,
  Trash2,
} from 'lucide-react'
import {
  api,
  crawlModeLabel,
  formatBytes,
  formatDuration,
  platformLabel,
} from '../api/client'
import type { TaskListItem } from '../api/types'
import { StatusBadge } from './Workbench'

export function Library() {
  const [items, setItems] = useState<TaskListItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)

  const [q, setQ] = useState('')
  const [platform, setPlatform] = useState('')
  const [crawlMode, setCrawlMode] = useState('')
  const [status, setStatus] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const [diskInfo, setDiskInfo] = useState<{
    total_bytes: number
    media_bytes: number
    soft_limit_bytes: number
    usage_ratio: number
  } | null>(null)
  const [toast, setToast] = useState('')

  const showToast = (msg: string) => {
    setToast(msg)
    setTimeout(() => setToast(''), 3000)
  }

  const fetchList = useCallback(async () => {
    setLoading(true)
    try {
      const [listRes, settingsRes] = await Promise.all([
        api.listTasks({ page: 1, page_size: 50, q, platform, crawl_mode: crawlMode, status }),
        api.getSettings(),
      ])
      setItems(listRes.items)
      setTotal(listRes.total)
      setDiskInfo(settingsRes.disk)
    } finally {
      setLoading(false)
    }
  }, [q, platform, crawlMode, status])

  useEffect(() => {
    fetchList()
  }, [fetchList])

  const toggleSelect = (id: string) => {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const handleBulkAction = async (keepSummary: boolean) => {
    if (!selected.length) return
    let freed = 0
    for (const id of selected) {
      const res = await api.deleteTask(id, keepSummary)
      freed += res.freed_bytes || 0
    }
    setSelected([])
    await fetchList()
    showToast(
      keepSummary
        ? `已清理所选任务的视频大文件，释放 ${formatBytes(freed)}（弹幕与 AI 总结已保留）`
        : `已删除所选任务，释放 ${formatBytes(freed)}`
    )
  }

  return (
    <div className="space-y-4">
      {toast && (
        <div role="status" className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-md bg-slate-900 px-4 py-2.5 text-xs font-medium text-white shadow-lg">
          <Check className="h-3.5 w-3.5 text-emerald-400" />
          {toast}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">历史资源库</h1>
          <p className="text-xs text-slate-500">
            共 {total} 条任务记录；支持仅删除大体积视频以释放磁盘，同时永久保留轻量清洗弹幕与 AI 总结报告
          </p>
        </div>

        {diskInfo && (
          <div className="flex items-center gap-3 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs">
            <HardDrive className="h-4 w-4 text-sky-600" />
            <div>
              <div className="font-mono-code tabular-nums text-slate-800">
                已用 {formatBytes(diskInfo.total_bytes)} / {formatBytes(diskInfo.soft_limit_bytes)}
                <span className="ml-2 text-slate-500">（媒体占 {formatBytes(diskInfo.media_bytes)}）</span>
              </div>
              <div className="mt-1 h-1.5 w-48 overflow-hidden rounded-full bg-slate-100">
                <div
                  className={`h-full rounded-full ${diskInfo.usage_ratio > 0.85 ? 'bg-rose-500' : 'bg-sky-500'}`}
                  style={{ width: `${Math.min(100, Math.round(diskInfo.usage_ratio * 100))}%` }}
                />
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Filters & Bulk Actions */}
      <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-lg border border-slate-200 bg-white p-3.5">
        <div className="flex flex-wrap items-center gap-2 flex-1">
          <div className="relative min-w-[200px] flex-1 max-w-sm">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="按标题、作者、BV 号检索..."
              className="w-full rounded-md border border-slate-300 pl-8 pr-3 py-1.5 text-xs focus:border-sky-500 focus:outline-none"
            />
          </div>
          <select
            value={platform}
            onChange={(e) => setPlatform(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">全部平台</option>
            <option value="bilibili">Bilibili</option>
            <option value="youtube">YouTube</option>
            <option value="acfun">AcFun</option>
            <option value="generic">其他站点</option>
          </select>
          <select
            value={crawlMode}
            onChange={(e) => setCrawlMode(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">全部模式</option>
            <option value="both">视频 + 弹幕</option>
            <option value="danmaku_only">仅弹幕</option>
            <option value="video_only">仅视频</option>
          </select>
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">全部状态</option>
            <option value="completed">已完成</option>
            <option value="failed">失败</option>
            <option value="crawling">进行中</option>
          </select>
        </div>

        {selected.length > 0 && (
          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-500">已选 {selected.length} 项</span>
            <button
              type="button"
              onClick={() => handleBulkAction(true)}
              className="inline-flex items-center gap-1 rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-100"
            >
              <Eraser className="h-3.5 w-3.5" />
              仅清视频保总结
            </button>
            <button
              type="button"
              onClick={() => handleBulkAction(false)}
              className="inline-flex items-center gap-1 rounded-md border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100"
            >
              <Trash2 className="h-3.5 w-3.5" />
              彻底删除
            </button>
          </div>
        )}
      </div>

      {/* Table */}
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
            <tr>
              <th className="w-10 px-4 py-3">
                <input
                  type="checkbox"
                  aria-label="全选"
                  checked={items.length > 0 && selected.length === items.length}
                  onChange={(e) => setSelected(e.target.checked ? items.map((i) => i.id) : [])}
                  className="rounded border-slate-300 text-sky-600"
                />
              </th>
              <th className="px-3 py-3 font-medium">视频标题与平台</th>
              <th className="px-3 py-3 font-medium">模式</th>
              <th className="px-3 py-3 font-medium">弹幕清洗</th>
              <th className="px-3 py-3 font-medium">媒体占用</th>
              <th className="px-3 py-3 font-medium">状态</th>
              <th className="px-4 py-3 font-medium text-right">操作</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {loading ? (
              <tr>
                <td colSpan={7} className="px-4 py-10 text-center text-slate-400">
                  正在加载历史任务...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-12 text-center text-slate-500">
                  没有符合条件的历史记录。前往{' '}
                  <Link to="/" className="text-sky-700 underline">
                    工作台
                  </Link>{' '}
                  创建第一个采集任务。
                </td>
              </tr>
            ) : (
              items.map((t) => (
                <tr key={t.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3">
                    <input
                      type="checkbox"
                      checked={selected.includes(t.id)}
                      onChange={() => toggleSelect(t.id)}
                      className="rounded border-slate-300 text-sky-600"
                    />
                  </td>
                  <td className="px-3 py-3 max-w-md">
                    <Link to={`/tasks/${t.id}`} className="font-medium text-slate-900 hover:text-sky-700 line-clamp-1">
                      {t.title}
                    </Link>
                    <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-500">
                      <span>{platformLabel(t.platform)}</span>
                      <span>·</span>
                      <span>{t.author || '未知作者'}</span>
                      <span>·</span>
                      <span className="font-mono-code tabular-nums">{formatDuration(t.duration_sec)}</span>
                    </div>
                  </td>
                  <td className="px-3 py-3">
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-700">
                      {crawlModeLabel(t.crawl_mode)}
                    </span>
                  </td>
                  <td className="px-3 py-3 font-mono-code tabular-nums text-slate-700">
                    {t.raw_danmaku_count > 0
                      ? `${t.raw_danmaku_count.toLocaleString()} → ${t.cleaned_danmaku_count.toLocaleString()}`
                      : '—'}
                  </td>
                  <td className="px-3 py-3 font-mono-code tabular-nums text-slate-600">
                    {t.media_size_bytes > 0 ? formatBytes(t.media_size_bytes) : '仅轻量数据'}
                  </td>
                  <td className="px-3 py-3">
                    <StatusBadge status={t.status} />
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <Link
                        to={`/tasks/${t.id}`}
                        className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-slate-700 hover:bg-slate-50"
                      >
                        详情
                        <ExternalLink className="h-3 w-3" />
                      </Link>
                      {t.has_video_file && (
                        <button
                          type="button"
                          title="仅删除视频文件，保留弹幕与总结"
                          onClick={async () => {
                            const res = await api.deleteTask(t.id, true)
                            await fetchList()
                            showToast(`已清理原视频，释放 ${formatBytes(res.freed_bytes)}`)
                          }}
                          className="rounded border border-amber-200 bg-amber-50 p-1.5 text-amber-700 hover:bg-amber-100"
                        >
                          <Eraser className="h-3.5 w-3.5" />
                        </button>
                      )}
                      <button
                        type="button"
                        title="彻底删除任务"
                        onClick={async () => {
                          await api.deleteTask(t.id, false)
                          await fetchList()
                          showToast('任务已彻底删除')
                        }}
                        className="rounded border border-rose-200 bg-rose-50 p-1.5 text-rose-700 hover:bg-rose-100"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
