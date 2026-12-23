import { useEffect, useState } from 'react'
import { CheckCircle2, KeyRound, Loader2, X, Zap } from 'lucide-react'
import { api } from '../api/client'
import { useLlm } from '../hooks/useLlmContext'

export function QuickLlmDrawer() {
  const { drawerOpen, closeQuickDrawer, providers, refreshProfiles } = useLlm()
  const [presetId, setPresetId] = useState('deepseek')
  const [name, setName] = useState('DeepSeek 默认模型')
  const [baseUrl, setBaseUrl] = useState('https://api.deepseek.com/v1')
  const [modelName, setModelName] = useState('deepseek-chat')
  const [apiKey, setApiKey] = useState('')
  const [testing, setTesting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string; ttft_ms: number | null } | null>(null)
  const [error, setError] = useState('')

  const activePreset = providers.find((p) => p.id === presetId)

  useEffect(() => {
    if (!activePreset) return
    setBaseUrl(activePreset.base_url)
    setModelName(activePreset.suggested_models[0] || '')
    setName(`${activePreset.label.split('（')[0].split(' (')[0]} 默认`)
    setTestResult(null)
    setError('')
  }, [presetId, activePreset])

  if (!drawerOpen) return null

  const handleTest = async () => {
    if (!activePreset) return
    setTesting(true)
    setTestResult(null)
    setError('')
    try {
      const res = await api.testLlmProfile({
        provider: activePreset.provider,
        base_url: baseUrl,
        api_key: apiKey,
        model_name: modelName,
      })
      setTestResult(res)
    } catch (err: any) {
      setError(err.message || '连接测试失败')
    } finally {
      setTesting(false)
    }
  }

  const handleSave = async () => {
    if (!activePreset) return
    if (activePreset.requires_key && !apiKey.trim()) {
      setError('请填入 API Key，或切换为本地 Ollama（免 Key）。')
      return
    }
    setSaving(true)
    setError('')
    try {
      await api.createLlmProfile({
        name: name.trim() || activePreset.label,
        provider: activePreset.provider,
        provider_preset: activePreset.id,
        base_url: baseUrl.trim(),
        api_key: apiKey.trim(),
        model_name: modelName.trim(),
        context_window: activePreset.default_context_window,
        supports_multimodal: activePreset.supports_multimodal,
        default_params_json: { temperature: 0.4, max_tokens: 4096 },
        is_default: true,
      })
      await refreshProfiles()
      setApiKey('')
      closeQuickDrawer()
    } catch (err: any) {
      setError(err.message || '保存配置失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/35 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-label="快速配置 LLM 模型"
    >
      <div className="flex h-full w-full max-w-md flex-col bg-white shadow-xl border-l border-slate-200">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-sky-600" />
            <h2 className="text-base font-semibold text-slate-900">快速启用 AI 智能总结</h2>
          </div>
          <button
            type="button"
            onClick={closeQuickDrawer}
            aria-label="关闭抽屉"
            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-5 space-y-4">
          <p className="text-sm text-slate-600 leading-relaxed">
            选择常用模型服务商并粘贴 API Key（本地加密存储于 <code className="font-mono-code text-xs bg-slate-100 px-1 py-0.5 rounded">data/.secret.key</code>），保存后即可立即流式生成视频与弹幕深度报告。
          </p>

          <div>
            <label htmlFor="quick-provider" className="block text-xs font-medium text-slate-700 mb-1.5">
              模型提供商
            </label>
            <select
              id="quick-provider"
              value={presetId}
              onChange={(e) => setPresetId(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
            >
              {providers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
            {activePreset && (
              <p className="mt-1.5 text-xs text-slate-500">{activePreset.description}</p>
            )}
          </div>

          <div>
            <label htmlFor="quick-key" className="block text-xs font-medium text-slate-700 mb-1.5">
              API Key {activePreset?.requires_key ? '' : '（本地部署可留空）'}
            </label>
            <input
              id="quick-key"
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={activePreset?.requires_key ? '粘贴您的 sk-... 或 API Key' : '本地服务无需填写'}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm font-mono-code focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="quick-model" className="block text-xs font-medium text-slate-700 mb-1.5">
                模型名称
              </label>
              <input
                id="quick-model"
                value={modelName}
                onChange={(e) => setModelName(e.target.value)}
                list="quick-model-suggestions"
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm font-mono-code focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
              />
              <datalist id="quick-model-suggestions">
                {(activePreset?.suggested_models || []).map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </div>
            <div>
              <label htmlFor="quick-name" className="block text-xs font-medium text-slate-700 mb-1.5">
                档案显示名称
              </label>
              <input
                id="quick-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
              />
            </div>
          </div>

          <div>
            <label htmlFor="quick-baseurl" className="block text-xs font-medium text-slate-700 mb-1.5">
              Base URL（已自动带出默认端点）
            </label>
            <input
              id="quick-baseurl"
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-xs font-mono-code text-slate-700 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
            />
          </div>

          {testResult && (
            <div
              className={`rounded-md border px-3 py-2.5 text-xs ${
                testResult.ok
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-rose-200 bg-rose-50 text-rose-800'
              }`}
            >
              <div className="flex items-center gap-1.5 font-medium">
                {testResult.ok && <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />}
                <span>
                  {testResult.message}
                  {testResult.ttft_ms !== null ? ` · 首字延迟 ${testResult.ttft_ms}ms` : ''}
                </span>
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2.5 text-xs text-rose-700">
              {error}
            </div>
          )}
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-slate-200 px-5 py-4 bg-slate-50">
          <button
            type="button"
            onClick={handleTest}
            disabled={testing}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            {testing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Zap className="h-4 w-4 text-amber-500" />}
            测试连接
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-700 disabled:opacity-50"
          >
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            保存并启用
          </button>
        </div>
      </div>
    </div>
  )
}
