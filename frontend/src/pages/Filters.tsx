import { useEffect, useState } from 'react'
import { Check, FlaskConical, Play, Plus, Save, Trash2 } from 'lucide-react'
import { api } from '../api/client'
import type { FilterPreset, FilterRulesConfig } from '../api/types'

const DEFAULT_SANDBOX_SAMPLE = `1.0|u1|第一
2.0|u2|前排打卡
3.0|u3|加v信 abc99881 领内部资料
10.0|flood|某厂充值了
11.0|flood|某厂充值了
12.0|flood|某厂充值了
13.0|flood|某厂充值了
25.0|u4|前方高能
26.5|u5|前方高能
28.0|u6|前方高能！
30.0|u7|注意看右上角室温变了，满载对比条件不一致
35.0|u8|asdfghjklzxc
40.0|u9|哈哈哈哈哈哈哈哈哈哈哈
45.0|u10|勘误：显存带宽按 256bit 28Gbps 算应为 896GB/s`

export function Filters() {
  const [presets, setPresets] = useState<FilterPreset[]>([])
  const [selectedId, setSelectedId] = useState<string>('preset_standard')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [rules, setRules] = useState<FilterRulesConfig>({})
  const [saving, setSaving] = useState(false)
  const [toast, setToast] = useState('')

  // Sandbox state
  const [sampleText, setSampleText] = useState(DEFAULT_SANDBOX_SAMPLE)
  const [sandboxLoading, setSandboxLoading] = useState(false)
  const [sandboxResult, setSandboxResult] = useState<{
    stats: any
    cleaned: any[]
    blocked: any[]
  } | null>(null)

  const showToast = (msg: string) => {
    setToast(msg)
    setTimeout(() => setToast(''), 2800)
  }

  const loadPresets = async () => {
    const list = await api.listFilterPresets()
    setPresets(list)
    const active = list.find((p) => p.id === selectedId) || list[0]
    if (active) {
      setSelectedId(active.id)
      setName(active.name)
      setDescription(active.description)
      setRules(active.rules_json || {})
    }
  }

  useEffect(() => {
    loadPresets().catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const selectPreset = (p: FilterPreset) => {
    setSelectedId(p.id)
    setName(p.name)
    setDescription(p.description)
    setRules(p.rules_json || {})
    setSandboxResult(null)
  }

  const activePreset = presets.find((p) => p.id === selectedId)

  const updateRule = <K extends keyof FilterRulesConfig>(key: K, val: FilterRulesConfig[K]) => {
    setRules((prev) => ({ ...prev, [key]: val }))
  }

  const handleSave = async () => {
    if (!activePreset) return
    setSaving(true)
    try {
      await api.updateFilterPreset(activePreset.id, {
        name,
        description,
        rules_json: rules,
      })
      await loadPresets()
      showToast('过滤规则已热保存并生效')
    } finally {
      setSaving(false)
    }
  }

  const handleCloneAsCustom = async () => {
    const created = await api.createFilterPreset({
      name: `${name}（自定义副本）`,
      description: description || '自定义弹幕过滤策略',
      rules_json: rules,
    })
    await loadPresets()
    selectPreset(created)
    showToast('已创建自定义预设')
  }

  const handleDelete = async () => {
    if (!activePreset || activePreset.is_builtin) return
    await api.deleteFilterPreset(activePreset.id)
    setSelectedId('preset_standard')
    await loadPresets()
    showToast('已删除自定义预设')
  }

  const handleRunSandbox = async () => {
    const lines = sampleText.split('\n').filter((l) => l.trim())
    if (!lines.length) return
    setSandboxLoading(true)
    try {
      const res = await api.previewFilterSandbox({
        sample_lines: lines,
        rules_json: rules,
      })
      setSandboxResult(res)
    } finally {
      setSandboxLoading(false)
    }
  }

  return (
    <div className="space-y-5">
      {toast && (
        <div role="status" className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-md bg-slate-900 px-4 py-2.5 text-xs font-medium text-white shadow-lg">
          <Check className="h-3.5 w-3.5 text-emerald-400" />
          {toast}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">弹幕四级过滤工作台</h1>
          <p className="text-xs text-slate-500">
            可视化调优 L1 规范化、L2 规则词库、L3 刷屏与复读折叠、L4 信息密度；所有变更即时写入 SQLite 热生效
          </p>
        </div>
        <button
          type="button"
          onClick={handleCloneAsCustom}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <Plus className="h-3.5 w-3.5" />
          另存为自定义预设
        </button>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 items-start">
        {/* Left: Preset List & Rule Editor */}
        <div className="space-y-4 lg:col-span-7">
          <div className="flex flex-wrap gap-2">
            {presets.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => selectPreset(p)}
                className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
                  p.id === selectedId
                    ? 'border-sky-600 bg-sky-600 text-white'
                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                }`}
              >
                {p.name}
                {p.is_builtin && (
                  <span className={`ml-1.5 text-[10px] ${p.id === selectedId ? 'text-sky-100' : 'text-slate-400'}`}>
                    内置
                  </span>
                )}
              </button>
            ))}
          </div>

          <div className="rounded-lg border border-slate-200 bg-white p-5 space-y-5">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">预设名称</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-sky-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">适用说明</label>
                <input
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs text-slate-700 focus:border-sky-500 focus:outline-none"
                />
              </div>
            </div>

            {/* L1 */}
            <RuleSection title="L1 · 文本规范化预处理">
              <Toggle label="启用 NFKC 全角转半角与零宽字符清除" checked={Boolean(rules.l1_normalize)} onChange={(v) => updateRule('l1_normalize', v)} />
              <Toggle label="压缩恶意拉长重复字符（如 哈哈哈哈哈 → 哈哈哈，保留情绪倍率）" checked={Boolean(rules.l1_compress_elongated)} onChange={(v) => updateRule('l1_compress_elongated', v)} />
              <Toggle label="繁简中文统一（提升复读聚合与大模型分词效率）" checked={Boolean(rules.l1_trad_to_simp)} onChange={(v) => updateRule('l1_trad_to_simp', v)} />
            </RuleSection>

            {/* L2 */}
            <RuleSection title="L2 · 规则与词库拦截">
              <Toggle label="拦截广告、微信号/QQ 群变体与推广外链" checked={Boolean(rules.l2_block_ads)} onChange={(v) => updateRule('l2_block_ads', v)} />
              <Toggle label="拦截打卡/灌水套话（第一、前排、火钳刘明、已三连等）" checked={Boolean(rules.l2_block_low_value)} onChange={(v) => updateRule('l2_block_low_value', v)} />
              <Toggle label="拦截纯标点、纯数字及过短碎片文本" checked={Boolean(rules.l2_block_invalid_chars)} onChange={(v) => updateRule('l2_block_invalid_chars', v)} />
              <Toggle label="拦截引战谩骂词库" checked={Boolean(rules.l2_block_toxic)} onChange={(v) => updateRule('l2_block_toxic', v)} />
              <Toggle label="临时开启剧透词拦截（适合悬疑/电影解说）" checked={Boolean(rules.l2_block_spoilers)} onChange={(v) => updateRule('l2_block_spoilers', v)} />
              <div className="flex items-center gap-3 pt-1">
                <label className="text-xs text-slate-600">最短有效字符数</label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={rules.l2_min_length ?? 2}
                  onChange={(e) => updateRule('l2_min_length', Number(e.target.value))}
                  className="w-20 rounded border border-slate-300 px-2 py-1 text-xs font-mono-code"
                />
              </div>
            </RuleSection>

            {/* L3 */}
            <RuleSection title="L3 · 防刷屏与时间窗复读折叠">
              <Toggle label="同发送者刷屏限流（按 midHash 识别高频复读）" checked={Boolean(rules.l3_same_user_flood)} onChange={(v) => updateRule('l3_same_user_flood', v)} />
              <Toggle label="开启群体复读智能折叠（保留 repeat_count 热度权重，省 99% Token）" checked={Boolean(rules.l3_group_fold)} onChange={(v) => updateRule('l3_group_fold', v)} />
              <Toggle label="严格去噪：折叠后丢弃纯情绪复读簇（如 哈哈哈 / 笑死）" checked={Boolean(rules.l3_drop_pure_emotion_clusters)} onChange={(v) => updateRule('l3_drop_pure_emotion_clusters', v)} />
              <div className="grid grid-cols-2 gap-3 pt-1 sm:grid-cols-3 text-xs">
                <div>
                  <label className="block text-slate-600 mb-1">同人窗长 (秒)</label>
                  <input
                    type="number"
                    min={3}
                    max={60}
                    value={rules.l3_user_window_sec ?? 10}
                    onChange={(e) => updateRule('l3_user_window_sec', Number(e.target.value))}
                    className="w-full rounded border border-slate-300 px-2 py-1 font-mono-code"
                  />
                </div>
                <div>
                  <label className="block text-slate-600 mb-1">同人上限 (条)</label>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={rules.l3_user_max_similar ?? 3}
                    onChange={(e) => updateRule('l3_user_max_similar', Number(e.target.value))}
                    className="w-full rounded border border-slate-300 px-2 py-1 font-mono-code"
                  />
                </div>
                <div>
                  <label className="block text-slate-600 mb-1">群体折叠窗 (秒)</label>
                  <input
                    type="number"
                    min={5}
                    max={60}
                    value={rules.l3_group_window_sec ?? 15}
                    onChange={(e) => updateRule('l3_group_window_sec', Number(e.target.value))}
                    className="w-full rounded border border-slate-300 px-2 py-1 font-mono-code"
                  />
                </div>
              </div>
            </RuleSection>

            {/* L4 & Custom Lists */}
            <RuleSection title="L4 · 信息密度与自定义黑白名单">
              <Toggle label="拦截键盘乱码（如 asdfghjkl）" checked={Boolean(rules.l4_block_gibberish)} onChange={(v) => updateRule('l4_block_gibberish', v)} />
              <Toggle label="启用信息密度评分筛选（仅保留高信息量观点/科普/勘误）" checked={Boolean(rules.l4_info_density_filter)} onChange={(v) => updateRule('l4_info_density_filter', v)} />

              <div className="grid grid-cols-1 gap-3 pt-2 sm:grid-cols-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">自定义黑名单词（每行一个）</label>
                  <textarea
                    rows={3}
                    value={(rules.custom_blacklist_words || []).join('\n')}
                    onChange={(e) =>
                      updateRule(
                        'custom_blacklist_words',
                        e.target.value.split('\n').map((s) => s.trim()).filter(Boolean)
                      )
                    }
                    placeholder="例如：剧透词、特定水军词"
                    className="w-full rounded border border-slate-300 p-2 text-xs font-mono-code focus:border-sky-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">自定义黑名单正则（每行一条）</label>
                  <textarea
                    rows={3}
                    value={(rules.custom_blacklist_regex || []).join('\n')}
                    onChange={(e) =>
                      updateRule(
                        'custom_blacklist_regex',
                        e.target.value.split('\n').map((s) => s.trim()).filter(Boolean)
                      )
                    }
                    placeholder="(?i)promo_code"
                    className="w-full rounded border border-slate-300 p-2 text-xs font-mono-code focus:border-sky-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">白名单保护词（永不误杀）</label>
                  <textarea
                    rows={3}
                    value={(rules.custom_whitelist_words || []).join('\n')}
                    onChange={(e) =>
                      updateRule(
                        'custom_whitelist_words',
                        e.target.value.split('\n').map((s) => s.trim()).filter(Boolean)
                      )
                    }
                    placeholder="例如：专业术语、特定人名"
                    className="w-full rounded border border-slate-300 p-2 text-xs font-mono-code focus:border-sky-500 focus:outline-none"
                  />
                </div>
              </div>
            </RuleSection>

            <div className="flex items-center justify-between border-t border-slate-100 pt-4">
              {activePreset && !activePreset.is_builtin ? (
                <button
                  type="button"
                  onClick={handleDelete}
                  className="inline-flex items-center gap-1 rounded-md border border-rose-200 px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  删除该预设
                </button>
              ) : (
                <span className="text-[11px] text-slate-400">内置预设可直接调参保存，或点击右上角另存副本</span>
              )}

              <button
                type="button"
                disabled={saving}
                onClick={handleSave}
                className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-sky-700 disabled:opacity-50"
              >
                <Save className="h-3.5 w-3.5" />
                保存当前规则
              </button>
            </div>
          </div>
        </div>

        {/* Right: Interactive Rule Sandbox */}
        <div className="rounded-lg border border-slate-200 bg-white p-5 space-y-4 lg:col-span-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <FlaskConical className="h-4 w-4 text-sky-600" />
              <h2 className="text-sm font-semibold text-slate-900">文本测试沙盒</h2>
            </div>
            <button
              type="button"
              onClick={handleRunSandbox}
              disabled={sandboxLoading}
              className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              <Play className="h-3 w-3 fill-current" />
              运行测试
            </button>
          </div>
          <p className="text-xs text-slate-500">
            每行一条样本弹幕（支持 <code className="font-mono-code bg-slate-100 px-1 rounded">秒数|用户ID|内容</code> 或纯文本），立即预览左侧规则的清洗、折叠与拦截命中详情。
          </p>

          <textarea
            rows={10}
            value={sampleText}
            onChange={(e) => setSampleText(e.target.value)}
            className="w-full rounded-md border border-slate-300 bg-slate-50/50 p-3 text-xs font-mono-code leading-relaxed focus:border-sky-500 focus:bg-white focus:outline-none"
          />

          {sandboxResult && (
            <div className="space-y-3 border-t border-slate-200 pt-3">
              <div className="flex flex-wrap items-center gap-2 text-xs font-mono-code tabular-nums">
                <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-700">
                  原始 {sandboxResult.stats.raw_count}
                </span>
                <span className="rounded bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-emerald-700">
                  保留 {sandboxResult.stats.cleaned_count}
                </span>
                <span className="rounded bg-amber-50 border border-amber-200 px-2 py-0.5 text-amber-800">
                  折叠 {sandboxResult.stats.breakdown.group_repeat_folded}
                </span>
                <span className="rounded bg-rose-50 border border-rose-200 px-2 py-0.5 text-rose-700">
                  拦截 {sandboxResult.blocked.length}
                </span>
              </div>

              <div>
                <div className="text-xs font-semibold text-emerald-800 mb-1.5">保留输出（含折叠计数）</div>
                <ul className="space-y-1 max-h-40 overflow-y-auto text-xs">
                  {sandboxResult.cleaned.map((c, i) => (
                    <li key={i} className="flex items-center justify-between gap-2 rounded bg-emerald-50/50 border border-emerald-100 px-2.5 py-1.5">
                      <span className="text-slate-800">{c.text}</span>
                      <div className="flex items-center gap-1.5 shrink-0 font-mono-code text-[11px]">
                        {c.repeat_count > 1 && (
                          <span className="rounded bg-amber-100 px-1.5 py-0.5 font-semibold text-amber-900">
                            x{c.repeat_count}
                          </span>
                        )}
                        <span className="text-slate-400">分 {c.info_score}</span>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>

              <div>
                <div className="text-xs font-semibold text-rose-800 mb-1.5">被拦截明细</div>
                <ul className="space-y-1 max-h-44 overflow-y-auto text-xs">
                  {sandboxResult.blocked.map((b, i) => (
                    <li key={i} className="rounded bg-rose-50/50 border border-rose-100 px-2.5 py-1.5">
                      <div className="text-slate-700 line-through decoration-rose-300">{b.text}</div>
                      <div className="text-[11px] text-rose-600">{b.reason}</div>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function RuleSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-2.5 border-t border-slate-100 pt-4">
      <h3 className="text-xs font-semibold text-slate-900">{title}</h3>
      <div className="space-y-2">{children}</div>
    </div>
  )
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-center gap-2.5 text-xs text-slate-700 cursor-pointer select-none">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="h-4 w-4 rounded border-slate-300 text-sky-600 focus:ring-sky-500"
      />
      <span>{label}</span>
    </label>
  )
}
