import React, { useEffect, useMemo, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  AlertCircle,
  Cpu,
  KeyRound,
  Loader2,
  MessageSquare,
  RefreshCw,
  Send,
  Sparkles,
  Square,
} from 'lucide-react'
import { api, parseTimecodeToSeconds } from '../api/client'
import type { ChatMessageItem, PromptTemplate, SummaryItem, SummaryScope } from '../api/types'
import { useLlm } from '../hooks/useLlmContext'

interface SummaryPanelProps {
  taskId: string
  crawlMode: string
  summaries: SummaryItem[]
  onSummariesUpdated: () => Promise<void>
  onSeek: (sec: number) => void
}

const SCOPE_TABS: { id: SummaryScope; label: string }[] = [
  { id: 'combined', label: '视弹融合总结' },
  { id: 'video', label: '仅视频总结' },
  { id: 'danmaku', label: '仅弹幕总结' },
]

/** Replace [MM:SS] or [HH:MM:SS] timestamps in Markdown with synthetic markdown links for clickable seek pills */
function linkifyTimestamps(md: string): string {
  return md.replace(/\[(\d{1,2}:\d{2}(?::\d{2})?)\]/g, '[$1](#seek-$1)')
}

export function SummaryPanel({
  taskId,
  crawlMode,
  summaries,
  onSummariesUpdated,
  onSeek,
}: SummaryPanelProps) {
  const { profiles, defaultProfile, openQuickDrawer } = useLlm()
  const [scope, setScope] = useState<SummaryScope>(
    crawlMode === 'danmaku_only' ? 'danmaku' : crawlMode === 'video_only' ? 'video' : 'combined'
  )
  const [templates, setTemplates] = useState<PromptTemplate[]>([])
  const [templateId, setTemplateId] = useState('tpl_general')
  const [profileId, setProfileId] = useState<string>('')
  const [estimate, setEstimate] = useState<{
    estimated_prompt_tokens: number
    safe_budget_tokens: number
    strategy: string
    chunk_count: number
    has_transcript: boolean
    has_danmaku: boolean
  } | null>(null)

  const [streamingId, setStreamingId] = useState<string | null>(null)
  const [streamingStatus, setStreamingStatus] = useState<string>('')
  const [streamingText, setStreamingText] = useState<string>('')
  const [errorMsg, setErrorMsg] = useState<string>('')

  // Follow-up multi-turn chat state
  const [chatMessages, setChatMessages] = useState<ChatMessageItem[]>([])
  const [question, setQuestion] = useState('')
  const [chatStreaming, setChatStreaming] = useState(false)
  const [chatDraft, setChatDraft] = useState('')
  const esRef = useRef<EventSource | null>(null)

  useEffect(() => {
    api.listPromptTemplates().then(setTemplates).catch(() => {})
  }, [])

  useEffect(() => {
    if (!profileId && defaultProfile) {
      setProfileId(defaultProfile.id)
    }
  }, [defaultProfile, profileId])

  // Load token pre-estimation whenever scope / template / model changes
  useEffect(() => {
    let cancelled = false
    api
      .estimateSummary(taskId, {
        scope,
        llm_profile_id: profileId || defaultProfile?.id,
        prompt_template_id: templateId,
      })
      .then((res) => {
        if (!cancelled) setEstimate(res)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [taskId, scope, templateId, profileId, defaultProfile?.id])

  const activeSummary = useMemo(() => {
    return summaries.find((s) => s.target_scope === scope) || null
  }, [summaries, scope])

  // Subscribe automatically if an active summary is currently streaming (e.g. from auto_summarize)
  useEffect(() => {
    if (activeSummary && activeSummary.status === 'streaming' && streamingId !== activeSummary.id) {
      subscribeSummaryStream(activeSummary.id)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSummary?.id, activeSummary?.status])

  // Load follow-up chat history for active summary
  useEffect(() => {
    if (!activeSummary?.id) {
      setChatMessages([])
      return
    }
    api.listChatMessages(activeSummary.id).then(setChatMessages).catch(() => {})
  }, [activeSummary?.id])

  useEffect(() => {
    return () => {
      esRef.current?.close()
    }
  }, [])

  const subscribeSummaryStream = (sumId: string) => {
    esRef.current?.close()
    setStreamingId(sumId)
    setStreamingText('')
    setStreamingStatus('正在连接模型流式输出...')
    setErrorMsg('')

    const es = new EventSource(`/api/v1/summaries/${sumId}/stream`)
    esRef.current = es

    es.addEventListener('status', (e: MessageEvent) => {
      try {
        const d = JSON.parse(e.data)
        setStreamingStatus(d.message || '')
      } catch {
        // ignore
      }
    })
    es.addEventListener('token', (e: MessageEvent) => {
      try {
        const d = JSON.parse(e.data)
        setStreamingStatus('')
        setStreamingText((prev) => prev + (d.delta || ''))
      } catch {
        // ignore
      }
    })
    es.addEventListener('done', async () => {
      es.close()
      setStreamingId(null)
      setStreamingStatus('')
      await onSummariesUpdated()
    })
    es.addEventListener('cancelled', async () => {
      es.close()
      setStreamingId(null)
      setStreamingStatus('')
      await onSummariesUpdated()
    })
    es.addEventListener('error', (e: MessageEvent) => {
      es.close()
      setStreamingId(null)
      setStreamingStatus('')
      try {
        const d = JSON.parse(e.data)
        setErrorMsg(d.error || '总结生成失败')
      } catch {
        setErrorMsg('总结流中断，请检查模型设置后重试')
      }
      onSummariesUpdated()
    })
  }

  const handleGenerate = async () => {
    if (!profiles.length) {
      openQuickDrawer()
      return
    }
    setErrorMsg('')
    try {
      const created = await api.createSummary(taskId, {
        scope,
        llm_profile_id: profileId || defaultProfile?.id,
        prompt_template_id: templateId,
      })
      subscribeSummaryStream(created.id)
    } catch (err: any) {
      setErrorMsg(err.message || '无法发起总结')
    }
  }

  const handleAbort = async () => {
    if (!streamingId) return
    await api.cancelSummary(streamingId).catch(() => {})
    esRef.current?.close()
    setStreamingId(null)
    await onSummariesUpdated()
  }

  const handleAskFollowUp = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!activeSummary || !question.trim() || chatStreaming) return
    if (!profiles.length) {
      openQuickDrawer()
      return
    }
    const qText = question.trim()
    setQuestion('')
    setChatStreaming(true)
    setChatDraft('')
    setChatMessages((prev) => [
      ...prev,
      { id: `tmp-${Date.now()}`, role: 'user', content: qText, created_at: new Date().toISOString() },
    ])

    try {
      const resp = await fetch(`/api/v1/summaries/${activeSummary.id}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: qText, llm_profile_id: profileId || defaultProfile?.id }),
      })
      if (!resp.ok || !resp.body) {
        throw new Error('追问请求失败')
      }
      const reader = resp.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let acc = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''
        for (const line of lines) {
          if (line.startsWith('data:')) {
            const payloadStr = line.slice(5).trim()
            try {
              const obj = JSON.parse(payloadStr)
              if (obj.delta) {
                acc += obj.delta
                setChatDraft(acc)
              }
              if (obj.error) {
                setErrorMsg(obj.error)
              }
            } catch {
              // ignore
            }
          }
        }
      }
      if (acc) {
        setChatMessages((prev) => [
          ...prev,
          { id: `ast-${Date.now()}`, role: 'assistant', content: acc, created_at: new Date().toISOString() },
        ])
      }
      setChatDraft('')
    } catch (err: any) {
      setErrorMsg(err.message || '追问失败')
    } finally {
      setChatStreaming(false)
    }
  }

  const markdownToRender =
    streamingId && streamingText
      ? streamingText
      : activeSummary?.content_markdown || ''

  const markdownComponents = useMemo(
    () => ({
      a: ({ href, children }: any) => {
        if (typeof href === 'string' && href.startsWith('#seek-')) {
          const tc = href.replace('#seek-', '')
          return (
            <button
              type="button"
              onClick={() => onSeek(parseTimecodeToSeconds(tc))}
              className="mx-0.5 inline-flex items-center rounded bg-sky-50 px-1.5 py-0.5 font-mono-code text-xs font-medium text-sky-700 border border-sky-200 hover:bg-sky-100 cursor-pointer tabular-nums"
              title={`点击跳转到 ${tc}`}
            >
              {children}
            </button>
          )
        }
        return (
          <a href={href} target="_blank" rel="noreferrer" className="text-sky-600 underline">
            {children}
          </a>
        )
      },
    }),
    [onSeek]
  )

  return (
    <div className="flex flex-col rounded-lg border border-slate-200 bg-white overflow-hidden">
      {/* Scope tabs + Controls */}
      <div className="border-b border-slate-200 bg-slate-50/80 px-4 pt-3 pb-3 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex rounded-md border border-slate-200 bg-white p-0.5" role="tablist">
            {SCOPE_TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={scope === t.id}
                onClick={() => setScope(t.id)}
                className={`rounded px-3 py-1 text-xs font-medium transition-colors ${
                  scope === t.id
                    ? 'bg-slate-900 text-white'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2">
            {streamingId ? (
              <button
                type="button"
                onClick={handleAbort}
                className="inline-flex items-center gap-1.5 rounded-md bg-rose-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-700"
              >
                <Square className="h-3 w-3 fill-current" />
                停止生成
              </button>
            ) : (
              <button
                type="button"
                onClick={handleGenerate}
                className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-sky-700"
              >
                {activeSummary ? <RefreshCw className="h-3.5 w-3.5" /> : <Sparkles className="h-3.5 w-3.5" />}
                {activeSummary ? '重新生成' : '生成 AI 总结'}
              </button>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            aria-label="选择 Prompt 模板"
            value={templateId}
            onChange={(e) => setTemplateId(e.target.value)}
            className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 focus:border-sky-500 focus:outline-none"
          >
            {templates.map((t) => (
              <option key={t.id} value={t.id}>
                模板：{t.name}
              </option>
            ))}
          </select>

          {profiles.length > 0 ? (
            <select
              aria-label="选择 LLM 模型档案"
              value={profileId || defaultProfile?.id || ''}
              onChange={(e) => setProfileId(e.target.value)}
              className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 focus:border-sky-500 focus:outline-none"
            >
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  模型：{p.name} ({p.model_name})
                </option>
              ))}
            </select>
          ) : (
            <button
              type="button"
              onClick={openQuickDrawer}
              className="inline-flex items-center gap-1 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-100"
            >
              <KeyRound className="h-3.5 w-3.5" />
              尚未配置模型，点击秒启
            </button>
          )}

          {estimate && (
            <span className="ml-auto inline-flex items-center gap-1.5 text-[11px] text-slate-500 font-mono-code tabular-nums">
              <Cpu className="h-3.5 w-3.5 text-slate-400" />
              预估输入 ~{estimate.estimated_prompt_tokens.toLocaleString()} tok ·{' '}
              {estimate.strategy === 'map_reduce' ? `Map-Reduce (${estimate.chunk_count}片)` : 'Direct 直出'}
            </span>
          )}
        </div>
      </div>

      {/* Report Content Area */}
      <div className="p-5 min-h-[360px] max-h-[640px] overflow-y-auto">
        {errorMsg && (
          <div className="mb-4 flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2.5 text-xs text-rose-800">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{errorMsg}</span>
          </div>
        )}

        {streamingStatus && (
          <div className="mb-3 flex items-center gap-2 rounded-md bg-sky-50 px-3 py-2 text-xs text-sky-800 border border-sky-200">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            <span>{streamingStatus}</span>
          </div>
        )}

        {markdownToRender ? (
          <div>
            {activeSummary && !streamingId && (
              <div className="mb-3 flex flex-wrap items-center gap-2 text-[11px] text-slate-500 border-b border-slate-100 pb-2">
                <span>模型：{activeSummary.model_display_name}</span>
                <span>·</span>
                <span className="font-mono-code tabular-nums">
                  输入 {activeSummary.prompt_tokens.toLocaleString()} / 输出 {activeSummary.completion_tokens.toLocaleString()} tok
                </span>
                <span>·</span>
                <span>策略：{activeSummary.strategy === 'map_reduce' ? '长视频分段 Map-Reduce' : 'Direct'}</span>
              </div>
            )}
            <div className="dl-markdown">
              <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
                {linkifyTimestamps(markdownToRender)}
              </ReactMarkdown>
            </div>
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center py-14 text-center">
            <Sparkles className="h-9 w-9 text-slate-300 mb-3" />
            <h4 className="text-sm font-medium text-slate-800">尚未生成该视角的智能总结</h4>
            <p className="mt-1 max-w-sm text-xs text-slate-500 leading-relaxed">
              系统已自动完成弹幕四级去噪与时间轴对齐。点击上方「生成 AI 总结」，即可流式获取带可点击时间戳的结构化洞察报告。
            </p>
            <button
              type="button"
              onClick={handleGenerate}
              className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-2 text-xs font-medium text-white hover:bg-sky-700"
            >
              <Sparkles className="h-3.5 w-3.5" />
              立即生成{SCOPE_TABS.find((t) => t.id === scope)?.label}
            </button>
          </div>
        )}
      </div>

      {/* Multi-turn follow-up Q&A */}
      {activeSummary && (
        <div className="border-t border-slate-200 bg-slate-50/70 p-4">
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-700 mb-2.5">
            <MessageSquare className="h-3.5 w-3.5 text-sky-600" />
            基于本视频转录与清洗弹幕继续追问
          </div>

          {(chatMessages.length > 0 || chatDraft) && (
            <div className="mb-3 max-h-60 overflow-y-auto space-y-2.5 pr-1">
              {chatMessages.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-md px-3 py-2 text-xs leading-relaxed ${
                    m.role === 'user'
                      ? 'ml-8 bg-slate-900 text-white'
                      : 'mr-4 border border-slate-200 bg-white text-slate-800 dl-markdown'
                  }`}
                >
                  {m.role === 'user' ? (
                    m.content
                  ) : (
                    <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
                      {linkifyTimestamps(m.content)}
                    </ReactMarkdown>
                  )}
                </div>
              ))}
              {chatDraft && (
                <div className="mr-4 rounded-md border border-sky-200 bg-white px-3 py-2 text-xs text-slate-800 dl-markdown">
                  <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
                    {linkifyTimestamps(chatDraft)}
                  </ReactMarkdown>
                </div>
              )}
            </div>
          )}

          <form onSubmit={handleAskFollowUp} className="flex gap-2">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={chatStreaming}
              placeholder="例如：观众对测试环境有哪些质疑？视频中提到的参数具体是多少？"
              className="flex-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
            />
            <button
              type="submit"
              disabled={chatStreaming || !question.trim()}
              className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {chatStreaming ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
              发送
            </button>
          </form>
        </div>
      )}
    </div>
  )
}
