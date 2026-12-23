import { useEffect, useState } from 'react'
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  FileText,
  HardDrive,
  KeyRound,
  Loader2,
  Mic,
  Plus,
  Save,
  Shield,
  Star,
  Trash2,
  Zap,
} from 'lucide-react'
import { api, formatBytes } from '../api/client'
import type { AppSettingsPayload, LlmProfile, PromptTemplate } from '../api/types'
import { useLlm } from '../hooks/useLlmContext'

type SettingsTab = 'llm' | 'prompts' | 'asr' | 'system'

export function Settings() {
  const { profiles, providers, refreshProfiles } = useLlm()
  const [tab, setTab] = useState<SettingsTab>('llm')
  const [toast, setToast] = useState('')

  // --- LLM Profile form ---
  const [editingProfileId, setEditingProfileId] = useState<string | null>(null)
  const [presetId, setPresetId] = useState('deepseek')
  const [pName, setPName] = useState('DeepSeek 日常速读')
  const [pBaseUrl, setPBaseUrl] = useState('https://api.deepseek.com/v1')
  const [pModel, setPModel] = useState('deepseek-chat')
  const [pKey, setPKey] = useState('')
  const [pCtx, setPCtx] = useState(64000)
  const [pMultimodal, setPMultimodal] = useState(false)
  const [pDefault, setPDefault] = useState(true)
  const [pShowAdv, setPShowAdv] = useState(false)
  const [pTemp, setPTemp] = useState(0.4)
  const [pMaxTok, setPMaxTok] = useState(4096)
  const [pProxy, setPProxy] = useState('')
  const [pChunks, setPChunks] = useState(3)
  const [testing, setTesting] = useState(false)
  const [testRes, setTestRes] = useState<{ ok: boolean; message: string; ttft_ms: number | null } | null>(null)

  // --- Prompt templates ---
  const [templates, setTemplates] = useState<PromptTemplate[]>([])
  const [tplId, setTplId] = useState<string | null>(null)
  const [tplName, setTplName] = useState('')
  const [tplDesc, setTplDesc] = useState('')
  const [tplScope, setTplScope] = useState<'all' | 'combined' | 'video' | 'danmaku'>('all')
  const [tplSys, setTplSys] = useState('')
  const [tplUser, setTplUser] = useState('')

  // --- Global App Settings (ASR + Credentials + Disk) ---
  const [appSettings, setAppSettings] = useState<AppSettingsPayload | null>(null)
  const [cloudAsrKey, setCloudAsrKey] = useState('')
  const [biliCookie, setBiliCookie] = useState('')
  const [ytCookie, setYtCookie] = useState('')
  const [biliCheck, setBiliCheck] = useState<{ valid: boolean; message: string } | null>(null)

  const showToast = (msg: string) => {
    setToast(msg)
    setTimeout(() => setToast(''), 3000)
  }

  const loadAll = async () => {
    const [tpls, st] = await Promise.all([api.listPromptTemplates(), api.getSettings()])
    setTemplates(tpls)
    setAppSettings(st)
    if (tpls.length && !tplId) {
      selectTemplate(tpls[0])
    }
  }

  useEffect(() => {
    loadAll().catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const selectTemplate = (t: PromptTemplate) => {
    setTplId(t.id)
    setTplName(t.name)
    setTplDesc(t.description)
    setTplScope(t.scope)
    setTplSys(t.system_prompt)
    setTplUser(t.user_prompt_template)
  }

  const handleSelectProviderPreset = (id: string) => {
    setPresetId(id)
    const found = providers.find((p) => p.id === id)
    if (!found) return
    setPBaseUrl(found.base_url)
    setPModel(found.suggested_models[0] || '')
    setPCtx(found.default_context_window)
    setPMultimodal(found.supports_multimodal)
    if (!editingProfileId) {
      setPName(`${found.label.split('（')[0].split(' (')[0]} 档案`)
    }
    setTestRes(null)
  }

  const startEditProfile = (p: LlmProfile) => {
    setEditingProfileId(p.id)
    setPresetId(p.provider_preset)
    setPName(p.name)
    setPBaseUrl(p.base_url)
    setPModel(p.model_name)
    setPKey('')
    setPCtx(p.context_window)
    setPMultimodal(p.supports_multimodal)
    setPDefault(p.is_default)
    setPTemp(p.default_params_json?.temperature ?? 0.4)
    setPMaxTok(p.default_params_json?.max_tokens ?? 4096)
    setPProxy(p.default_params_json?.proxy_url ?? '')
    setPChunks(p.default_params_json?.max_concurrent_chunks ?? 3)
    setTestRes(null)
  }

  const resetProfileForm = () => {
    setEditingProfileId(null)
    handleSelectProviderPreset('deepseek')
    setPKey('')
    setPDefault(profiles.length === 0)
  }

  const activeCatalog = providers.find((p) => p.id === presetId)

  const handleSaveProfile = async () => {
    const providerType = activeCatalog?.provider || 'openai_compat'
    const payload = {
      name: pName.trim() || pModel,
      provider: providerType,
      provider_preset: presetId,
      base_url: pBaseUrl.trim(),
      api_key: pKey.trim() ? pKey.trim() : undefined,
      model_name: pModel.trim(),
      context_window: pCtx,
      supports_multimodal: pMultimodal,
      default_params_json: {
        temperature: pTemp,
        max_tokens: pMaxTok,
        proxy_url: pProxy.trim(),
        max_concurrent_chunks: pChunks,
      },
      is_default: pDefault,
    }
    if (editingProfileId) {
      await api.updateLlmProfile(editingProfileId, payload)
      showToast('LLM 配置档案已更新')
    } else {
      await api.createLlmProfile(payload)
      showToast('已新增 LLM 配置档案')
    }
    setPKey('')
    await refreshProfiles()
  }

  const handleTestProfile = async () => {
    setTesting(true)
    setTestRes(null)
    try {
      const res = await api.testLlmProfile({
        profile_id: editingProfileId || undefined,
        provider: activeCatalog?.provider || 'openai_compat',
        base_url: pBaseUrl,
        api_key: pKey,
        model_name: pModel,
        proxy_url: pProxy || undefined,
      })
      setTestRes(res)
    } catch (err: any) {
      setTestRes({ ok: false, ttft_ms: null, message: err.message || '连接失败' })
    } finally {
      setTesting(false)
    }
  }

  const handleSaveTemplate = async () => {
    if (!tplName.trim()) return
    if (tplId) {
      await api.updatePromptTemplate(tplId, {
        name: tplName,
        description: tplDesc,
        scope: tplScope,
        system_prompt: tplSys,
        user_prompt_template: tplUser,
      })
      showToast('Prompt 模板已保存')
    } else {
      const created = await api.createPromptTemplate({
        name: tplName,
        description: tplDesc,
        scope: tplScope,
        system_prompt: tplSys,
        user_prompt_template: tplUser,
      })
      setTplId(created.id)
      showToast('已新建 Prompt 模板')
    }
    await loadAll()
  }

  const handleSaveSettings = async (patch: {
    system?: Record<string, unknown>
    asr?: Record<string, unknown>
    credentials?: Record<string, unknown>
  }) => {
    const updated = await api.updateSettings(patch)
    setAppSettings(updated)
    setCloudAsrKey('')
    setBiliCookie('')
    setYtCookie('')
    showToast('设置已保存并热生效（无需重启服务）')
  }

  return (
    <div className="space-y-5">
      {toast && (
        <div role="status" className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-md bg-slate-900 px-4 py-2.5 text-xs font-medium text-white shadow-lg">
          <Check className="h-3.5 w-3.5 text-emerald-400" />
          {toast}
        </div>
      )}

      <div>
        <h1 className="text-lg font-semibold text-slate-900">LLM 与系统设置中心</h1>
        <p className="text-xs text-slate-500">
          所有 API Key 与可选 Cookie 均经本地 Fernet 对称加密落库，接口仅返回脱敏掩码；全部参数修改后即刻热生效
        </p>
      </div>

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-3" role="tablist">
        {[
          { id: 'llm', label: 'LLM 模型档案', icon: Cpu },
          { id: 'prompts', label: 'Prompt 场景模板', icon: FileText },
          { id: 'asr', label: '字幕与语音转写 (ASR)', icon: Mic },
          { id: 'system', label: '站点凭证与存储策略', icon: Shield },
        ].map((item) => {
          const Icon = item.icon
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              onClick={() => setTab(item.id as SettingsTab)}
              className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-2 text-xs font-medium transition-colors ${
                tab === item.id
                  ? 'bg-slate-900 text-white'
                  : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {item.label}
            </button>
          )
        })}
      </div>

      {/* TAB 1: LLM Profiles */}
      {tab === 'llm' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 items-start">
          <div className="space-y-3 lg:col-span-5">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">已保存档案 ({profiles.length})</h2>
              <button
                type="button"
                onClick={resetProfileForm}
                className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <Plus className="h-3.5 w-3.5" />
                新建档案
              </button>
            </div>

            {profiles.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-300 bg-white p-6 text-center text-xs text-slate-500">
                暂未配置 LLM 模型档案。请在右侧选择提供商（如 DeepSeek、通义千问、Gemini、Claude 或本地 Ollama）创建您的第一个档案。
              </div>
            ) : (
              <div className="space-y-2.5">
                {profiles.map((p) => (
                  <div
                    key={p.id}
                    className={`rounded-lg border p-3.5 bg-white transition-colors ${
                      editingProfileId === p.id ? 'border-sky-500 ring-1 ring-sky-500/20' : 'border-slate-200'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => startEditProfile(p)}
                        className="text-left min-w-0 flex-1"
                      >
                        <div className="flex items-center gap-1.5">
                          <span className="text-sm font-semibold text-slate-900 truncate">{p.name}</span>
                          {p.is_default && (
                            <span className="inline-flex items-center gap-0.5 rounded bg-sky-50 border border-sky-200 px-1.5 py-0.5 text-[10px] font-medium text-sky-700">
                              <Star className="h-2.5 w-2.5 fill-current" />
                              默认
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 font-mono-code text-xs text-slate-600 truncate">
                          {p.model_name} · {(p.context_window / 1000).toFixed(0)}k 上下文
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-400 font-mono-code truncate">
                          Key: {p.has_api_key ? p.api_key_masked : '无需 Key / 未填'}
                        </div>
                      </button>

                      <button
                        type="button"
                        aria-label="删除档案"
                        onClick={async () => {
                          await api.deleteLlmProfile(p.id)
                          if (editingProfileId === p.id) resetProfileForm()
                          await refreshProfiles()
                          showToast('已删除模型档案')
                        }}
                        className="rounded p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-lg border border-slate-200 bg-white p-5 space-y-4 lg:col-span-7">
            <h2 className="text-sm font-semibold text-slate-900">
              {editingProfileId ? '编辑模型档案' : '新增模型档案'}
            </h2>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">模型提供商预设</label>
                <select
                  value={presetId}
                  onChange={(e) => handleSelectProviderPreset(e.target.value)}
                  className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900"
                >
                  {providers.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">档案显示名称</label>
                <input
                  value={pName}
                  onChange={(e) => setPName(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
            </div>

            {activeCatalog && (
              <p className="text-xs text-slate-500 bg-slate-50 rounded px-3 py-2 border border-slate-100">
                {activeCatalog.description}
              </p>
            )}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  API Key {editingProfileId ? '（留空则保持原加密密钥不变）' : ''}
                </label>
                <input
                  type="password"
                  value={pKey}
                  onChange={(e) => setPKey(e.target.value)}
                  placeholder={activeCatalog?.requires_key ? 'sk-...' : '本地部署免 Key'}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-xs font-mono-code"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">模型名称 (Model)</label>
                <input
                  value={pModel}
                  onChange={(e) => setPModel(e.target.value)}
                  list="settings-model-list"
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-xs font-mono-code"
                />
                <datalist id="settings-model-list">
                  {(activeCatalog?.suggested_models || []).map((m) => (
                    <option key={m} value={m} />
                  ))}
                </datalist>
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Base URL</label>
              <input
                value={pBaseUrl}
                onChange={(e) => setPBaseUrl(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-xs font-mono-code text-slate-700"
              />
            </div>

            <div className="flex flex-wrap items-center gap-4 text-xs">
              <label className="inline-flex items-center gap-2 text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={pDefault}
                  onChange={(e) => setPDefault(e.target.checked)}
                  className="rounded border-slate-300 text-sky-600"
                />
                设为全局默认模型
              </label>
              <label className="inline-flex items-center gap-2 text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={pMultimodal}
                  onChange={(e) => setPMultimodal(e.target.checked)}
                  className="rounded border-slate-300 text-sky-600"
                />
                支持关键帧多模态理解
              </label>
              <button
                type="button"
                onClick={() => setPShowAdv((v) => !v)}
                className="ml-auto inline-flex items-center gap-1 text-slate-500 hover:text-slate-900"
              >
                高级参数
                {pShowAdv ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
              </button>
            </div>

            {pShowAdv && (
              <div className="grid grid-cols-2 gap-3 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs sm:grid-cols-4">
                <div>
                  <label className="block text-slate-600 mb-1">上下文窗口</label>
                  <input
                    type="number"
                    value={pCtx}
                    onChange={(e) => setPCtx(Number(e.target.value))}
                    className="w-full rounded border border-slate-300 bg-white px-2 py-1 font-mono-code"
                  />
                </div>
                <div>
                  <label className="block text-slate-600 mb-1">Temperature</label>
                  <input
                    type="number"
                    step="0.1"
                    min={0}
                    max={2}
                    value={pTemp}
                    onChange={(e) => setPTemp(Number(e.target.value))}
                    className="w-full rounded border border-slate-300 bg-white px-2 py-1 font-mono-code"
                  />
                </div>
                <div>
                  <label className="block text-slate-600 mb-1">Max Tokens</label>
                  <input
                    type="number"
                    value={pMaxTok}
                    onChange={(e) => setPMaxTok(Number(e.target.value))}
                    className="w-full rounded border border-slate-300 bg-white px-2 py-1 font-mono-code"
                  />
                </div>
                <div>
                  <label className="block text-slate-600 mb-1">分片并发数</label>
                  <input
                    type="number"
                    min={1}
                    max={8}
                    value={pChunks}
                    onChange={(e) => setPChunks(Number(e.target.value))}
                    className="w-full rounded border border-slate-300 bg-white px-2 py-1 font-mono-code"
                  />
                </div>
                <div className="col-span-2 sm:col-span-4">
                  <label className="block text-slate-600 mb-1">自定义 HTTP/SOCKS 代理（可选）</label>
                  <input
                    value={pProxy}
                    onChange={(e) => setPProxy(e.target.value)}
                    placeholder="例如 http://127.0.0.1:7890"
                    className="w-full rounded border border-slate-300 bg-white px-2 py-1 font-mono-code"
                  />
                </div>
              </div>
            )}

            {testRes && (
              <div
                className={`rounded-md border px-3 py-2 text-xs ${
                  testRes.ok
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-rose-200 bg-rose-50 text-rose-800'
                }`}
              >
                <div className="flex items-center gap-1.5 font-medium">
                  {testRes.ok && <CheckCircle2 className="h-3.5 w-3.5" />}
                  <span>
                    {testRes.message}
                    {testRes.ttft_ms !== null ? `（首字延迟 TTFT: ${testRes.ttft_ms}ms）` : ''}
                  </span>
                </div>
              </div>
            )}

            <div className="flex items-center justify-end gap-2 border-t border-slate-100 pt-3">
              <button
                type="button"
                disabled={testing}
                onClick={handleTestProfile}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                {testing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Zap className="h-3.5 w-3.5 text-amber-500" />}
                测试连通性
              </button>
              <button
                type="button"
                onClick={handleSaveProfile}
                className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-sky-700"
              >
                <Save className="h-3.5 w-3.5" />
                保存档案
              </button>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Prompt Templates */}
      {tab === 'prompts' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 items-start">
          <div className="space-y-2 lg:col-span-4">
            <div className="flex items-center justify-between mb-1">
              <h2 className="text-sm font-semibold text-slate-900">场景模板 ({templates.length})</h2>
              <button
                type="button"
                onClick={() => {
                  setTplId(null)
                  setTplName('自定义总结模板')
                  setTplDesc('')
                  setTplScope('all')
                  setTplSys('你是专业的视频内容与弹幕分析师。')
                  setTplUser('请总结《{{video_title}}》：\n\n高能时刻：\n{{highlight_moments}}\n\n时间轴：\n{{danmaku_timeline}}')
                }}
                className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <Plus className="h-3.5 w-3.5" />
                新建模板
              </button>
            </div>
            {templates.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => selectTemplate(t)}
                className={`w-full rounded-lg border p-3 text-left transition-colors ${
                  tplId === t.id
                    ? 'border-sky-600 bg-sky-50/50'
                    : 'border-slate-200 bg-white hover:bg-slate-50'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-900">{t.name}</span>
                  {t.is_builtin && <span className="text-[10px] text-slate-400">内置</span>}
                </div>
                <p className="mt-1 text-[11px] text-slate-500 line-clamp-2">{t.description}</p>
              </button>
            ))}
          </div>

          <div className="rounded-lg border border-slate-200 bg-white p-5 space-y-3.5 lg:col-span-8">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label className="block text-xs font-medium text-slate-700 mb-1">模板名称</label>
                <input
                  value={tplName}
                  onChange={(e) => setTplName(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">适用范围</label>
                <select
                  value={tplScope}
                  onChange={(e) => setTplScope(e.target.value as any)}
                  className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="all">通用（全部视角）</option>
                  <option value="combined">视弹融合</option>
                  <option value="video">仅视频</option>
                  <option value="danmaku">仅弹幕</option>
                </select>
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">System Prompt（角色设定）</label>
              <textarea
                rows={3}
                value={tplSys}
                onChange={(e) => setTplSys(e.target.value)}
                className="w-full rounded-md border border-slate-300 p-2.5 text-xs leading-relaxed"
              />
            </div>

            <div>
              <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
                <label className="text-xs font-medium text-slate-700">User Prompt 模板（点击变量插入）</label>
                <div className="flex flex-wrap gap-1">
                  {['{{video_title}}', '{{transcript}}', '{{danmaku_timeline}}', '{{highlight_moments}}'].map((v) => (
                    <button
                      key={v}
                      type="button"
                      onClick={() => setTplUser((prev) => `${prev}\n${v}`)}
                      className="rounded bg-slate-100 px-1.5 py-0.5 font-mono-code text-[11px] text-sky-700 hover:bg-sky-50"
                    >
                      {v}
                    </button>
                  ))}
                </div>
              </div>
              <textarea
                rows={11}
                value={tplUser}
                onChange={(e) => setTplUser(e.target.value)}
                className="w-full rounded-md border border-slate-300 p-2.5 text-xs font-mono-code leading-relaxed"
              />
            </div>

            <div className="flex items-center justify-between border-t border-slate-100 pt-3">
              {tplId && !templates.find((t) => t.id === tplId)?.is_builtin ? (
                <button
                  type="button"
                  onClick={async () => {
                    await api.deletePromptTemplate(tplId)
                    setTplId(null)
                    await loadAll()
                    showToast('已删除自定义模板')
                  }}
                  className="inline-flex items-center gap-1 rounded border border-rose-200 px-3 py-1.5 text-xs text-rose-700 hover:bg-rose-50"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  删除模板
                </button>
              ) : (
                <span className="text-[11px] text-slate-400">内置模板支持直接修改定制</span>
              )}
              <button
                type="button"
                onClick={handleSaveTemplate}
                className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-sky-700"
              >
                <Save className="h-3.5 w-3.5" />
                保存模板
              </button>
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: ASR & Subtitles */}
      {tab === 'asr' && appSettings && (
        <div className="max-w-3xl rounded-lg border border-slate-200 bg-white p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">三路智能视频理解与语音转写降级策略</h2>
            <span
              className={`rounded px-2 py-0.5 text-xs font-medium ${
                appSettings.capabilities.ffmpeg_available
                  ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  : 'bg-amber-50 text-amber-800 border border-amber-200'
              }`}
            >
              FFmpeg: {appSettings.capabilities.ffmpeg_available ? '已就绪' : '未检测到'}
            </span>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
            <div>
              <label className="block font-medium text-slate-700 mb-1">默认提取优先级</label>
              <select
                value={appSettings.asr.strategy}
                onChange={(e) =>
                  setAppSettings({
                    ...appSettings,
                    asr: { ...appSettings.asr, strategy: e.target.value as any },
                  })
                }
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2"
              >
                <option value="subtitle_first">平台 CC/AI 字幕优先 → 自动降级 ASR（推荐）</option>
                <option value="cloud_whisper">无字幕时优先调用云端 Whisper API</option>
                <option value="local_whisper">无字幕时调用本地 faster-whisper</option>
                <option value="multimodal_first">支持多模态时结合关键帧画面理解</option>
              </select>
            </div>

            <div>
              <label className="block font-medium text-slate-700 mb-1">本地 faster-whisper 模型尺寸</label>
              <select
                value={appSettings.asr.local_model_size}
                onChange={(e) =>
                  setAppSettings({
                    ...appSettings,
                    asr: { ...appSettings.asr, local_model_size: e.target.value },
                  })
                }
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2"
              >
                <option value="tiny">tiny（极快 / 低内存）</option>
                <option value="base">base</option>
                <option value="small">small（均衡推荐）</option>
                <option value="medium">medium（高精度）</option>
                <option value="large-v3">large-v3（最高精度）</option>
              </select>
            </div>

            <div>
              <label className="block font-medium text-slate-700 mb-1">云端 Whisper API Base URL</label>
              <input
                value={appSettings.asr.cloud_api_base}
                onChange={(e) =>
                  setAppSettings({
                    ...appSettings,
                    asr: { ...appSettings.asr, cloud_api_base: e.target.value },
                  })
                }
                className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono-code"
              />
            </div>

            <div>
              <label className="block font-medium text-slate-700 mb-1">
                云端 Whisper API Key {appSettings.asr.has_cloud_api_key ? `（已保存: ${appSettings.asr.cloud_api_key_masked}）` : '（可选）'}
              </label>
              <input
                type="password"
                value={cloudAsrKey}
                onChange={(e) => setCloudAsrKey(e.target.value)}
                placeholder="留空保持不变"
                className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono-code"
              />
            </div>
          </div>

          <div className="border-t border-slate-100 pt-3">
            <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={appSettings.asr.enable_keyframes}
                onChange={(e) =>
                  setAppSettings({
                    ...appSettings,
                    asr: { ...appSettings.asr, enable_keyframes: e.target.checked },
                  })
                }
                className="rounded border-slate-300 text-sky-600"
              />
              启用高能时刻/场景切换关键帧抽取（适合 PPT 课程与硬件拆解，供 Gemini 等多模态模型读图）
            </label>
          </div>

          <div className="flex justify-end border-t border-slate-100 pt-3">
            <button
              type="button"
              onClick={() =>
                handleSaveSettings({
                  asr: {
                    ...appSettings.asr,
                    ...(cloudAsrKey ? { cloud_api_key: cloudAsrKey } : {}),
                  },
                })
              }
              className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-sky-700"
            >
              <Save className="h-3.5 w-3.5" />
              保存转写设置
            </button>
          </div>
        </div>
      )}

      {/* TAB 4: Site Credentials & Storage */}
      {tab === 'system' && appSettings && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          {/* Site Cookies */}
          <div className="rounded-lg border border-slate-200 bg-white p-5 space-y-4">
            <div className="flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-sky-600" />
              <h2 className="text-sm font-semibold text-slate-900">可选站点凭证（本地加密）</h2>
            </div>
            <p className="text-xs text-slate-500">
              公开视频与基础弹幕免登录即可抓取。如需抓取 1080P 高码率 / 4K 画质或更完整历史弹幕，可粘贴浏览器 Cookie。
            </p>

            <div className="space-y-3 text-xs">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="font-medium text-slate-700">
                    Bilibili Cookie {appSettings.credentials.bilibili_has_cookie ? `（已存: ${appSettings.credentials.bilibili_cookie_masked}）` : ''}
                  </label>
                  {appSettings.credentials.bilibili_has_cookie && (
                    <button
                      type="button"
                      onClick={async () => {
                        const res = await api.verifyBilibiliCookie()
                        setBiliCheck(res)
                      }}
                      className="text-sky-700 hover:underline"
                    >
                      检测有效性
                    </button>
                  )}
                </div>
                <textarea
                  rows={2}
                  value={biliCookie}
                  onChange={(e) => setBiliCookie(e.target.value)}
                  placeholder="粘贴 SESSDATA=...; buvid3=...（留空保持原凭证）"
                  className="w-full rounded-md border border-slate-300 p-2 font-mono-code"
                />
                {biliCheck && (
                  <div className={`mt-1 text-[11px] ${biliCheck.valid ? 'text-emerald-700' : 'text-rose-600'}`}>
                    {biliCheck.message}
                  </div>
                )}
              </div>

              <div>
                <label className="block font-medium text-slate-700 mb-1">
                  YouTube Cookie {appSettings.credentials.youtube_has_cookie ? `（已存: ${appSettings.credentials.youtube_cookie_masked}）` : ''}
                </label>
                <textarea
                  rows={2}
                  value={ytCookie}
                  onChange={(e) => setYtCookie(e.target.value)}
                  placeholder="可选，用于突破年龄限制或高频限流"
                  className="w-full rounded-md border border-slate-300 p-2 font-mono-code"
                />
              </div>
            </div>

            <div className="flex justify-end border-t border-slate-100 pt-3">
              <button
                type="button"
                onClick={() =>
                  handleSaveSettings({
                    credentials: {
                      ...(biliCookie ? { bilibili_cookie: biliCookie } : {}),
                      ...(ytCookie ? { youtube_cookie: ytCookie } : {}),
                    },
                  })
                }
                className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-sky-700"
              >
                <Save className="h-3.5 w-3.5" />
                加密保存凭证
              </button>
            </div>
          </div>

          {/* Concurrency & Disk Retention */}
          <div className="rounded-lg border border-slate-200 bg-white p-5 space-y-4">
            <div className="flex items-center gap-2">
              <HardDrive className="h-4 w-4 text-sky-600" />
              <h2 className="text-sm font-semibold text-slate-900">并发调度与磁盘配额</h2>
            </div>

            <div className="rounded-md bg-slate-50 border border-slate-200 p-3 text-xs space-y-1.5">
              <div className="flex justify-between font-mono-code tabular-nums">
                <span className="text-slate-600">本地 data/ 目录占用</span>
                <span className="font-semibold text-slate-900">
                  {formatBytes(appSettings.disk.total_bytes)} / {formatBytes(appSettings.disk.soft_limit_bytes)}
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                <div
                  className="h-full rounded-full bg-sky-600"
                  style={{ width: `${Math.min(100, Math.round(appSettings.disk.usage_ratio * 100))}%` }}
                />
              </div>
              <div className="text-[11px] text-slate-500">
                其中视频/音频文件占 {formatBytes(appSettings.disk.media_bytes)}，弹幕与数据库仅占{' '}
                {formatBytes(appSettings.disk.data_bytes)}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <label className="block font-medium text-slate-700 mb-1">最大并发采集任务数</label>
                <input
                  type="number"
                  min={1}
                  max={6}
                  value={appSettings.system.max_concurrent_tasks}
                  onChange={(e) =>
                    setAppSettings({
                      ...appSettings,
                      system: { ...appSettings.system, max_concurrent_tasks: Number(e.target.value) },
                    })
                  }
                  className="w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono-code"
                />
              </div>
              <div>
                <label className="block font-medium text-slate-700 mb-1">媒体文件保留天数</label>
                <input
                  type="number"
                  min={1}
                  max={365}
                  value={appSettings.system.data_retention_days}
                  onChange={(e) =>
                    setAppSettings({
                      ...appSettings,
                      system: { ...appSettings.system, data_retention_days: Number(e.target.value) },
                    })
                  }
                  className="w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono-code"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={appSettings.system.auto_clean_media}
                onChange={(e) =>
                  setAppSettings({
                    ...appSettings,
                    system: { ...appSettings.system, auto_clean_media: e.target.checked },
                  })
                }
                className="rounded border-slate-300 text-sky-600"
              />
              自动清理过期原视频（永久保留体积极小的清洗弹幕与 AI 总结报告）
            </label>

            <div className="flex items-center justify-between border-t border-slate-100 pt-3">
              <button
                type="button"
                onClick={async () => {
                  const res = await api.runStorageCleanup()
                  setAppSettings({ ...appSettings, disk: res.disk })
                  showToast(`清理完成：移除 ${res.removed_files} 个过期文件，释放 ${formatBytes(res.freed_bytes)}`)
                }}
                className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                立即清理过期媒体
              </button>
              <button
                type="button"
                onClick={() => handleSaveSettings({ system: appSettings.system })}
                className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-sky-700"
              >
                <Save className="h-3.5 w-3.5" />
                保存系统设置
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
