import type { FilterStats } from '../api/types'

interface FilterFunnelProps {
  stats: FilterStats
}

const LABELS: { key: keyof FilterStats['breakdown']; label: string; color: string }[] = [
  { key: 'group_repeat_folded', label: 'L3 群体复读时间窗折叠', color: 'bg-amber-500' },
  { key: 'low_value_template_blocked', label: 'L2 打卡与低质灌水拦截', color: 'bg-sky-500' },
  { key: 'same_user_flood_blocked', label: 'L3 同发送者刷屏拦截', color: 'bg-orange-500' },
  { key: 'spam_ad_blocked', label: 'L2 广告与引流拦截', color: 'bg-rose-500' },
  { key: 'invalid_char_blocked', label: 'L2 无效标点/纯数字拦截', color: 'bg-slate-400' },
  { key: 'toxic_or_spoiler_blocked', label: 'L2 辱骂/引战/剧透拦截', color: 'bg-rose-700' },
  { key: 'info_density_blocked', label: 'L4 乱码与低信息密度过滤', color: 'bg-teal-600' },
  { key: 'custom_rule_blocked', label: '自定义黑名单/正则命中', color: 'bg-slate-700' },
]

export function FilterFunnel({ stats }: FilterFunnelProps) {
  const raw = Math.max(1, stats.raw_count)
  const reductionPct = (stats.reduction_ratio * 100).toFixed(1)

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 gap-2.5">
        <div className="rounded-md border border-slate-200 bg-slate-50 p-2.5">
          <div className="text-[11px] text-slate-500">原始全量</div>
          <div className="mt-0.5 text-lg font-semibold font-mono-code tabular-nums text-slate-900">
            {stats.raw_count.toLocaleString()}
          </div>
        </div>
        <div className="rounded-md border border-emerald-200 bg-emerald-50/70 p-2.5">
          <div className="text-[11px] text-emerald-700">清洗有效</div>
          <div className="mt-0.5 text-lg font-semibold font-mono-code tabular-nums text-emerald-800">
            {stats.cleaned_count.toLocaleString()}
          </div>
        </div>
        <div className="rounded-md border border-sky-200 bg-sky-50/70 p-2.5">
          <div className="text-[11px] text-sky-700">压缩 / 省 Token</div>
          <div className="mt-0.5 text-sm font-semibold font-mono-code tabular-nums text-sky-900">
            {reductionPct}%
            <span className="block text-[11px] font-normal text-sky-700">
              ~{stats.estimated_token_saved.toLocaleString()} tok
            </span>
          </div>
        </div>
      </div>

      <div className="space-y-2">
        {LABELS.map((item) => {
          const val = stats.breakdown?.[item.key] ?? 0
          const pct = Math.min(100, (val / raw) * 100)
          return (
            <div key={item.key} className="space-y-1">
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-600">{item.label}</span>
                <span className="font-mono-code tabular-nums text-slate-800 font-medium">
                  {val.toLocaleString()}
                  <span className="ml-1 text-slate-400 font-normal">({pct.toFixed(1)}%)</span>
                </span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className={`h-full rounded-full ${item.color}`}
                  style={{ width: `${Math.max(val > 0 ? 2 : 0, pct)}%` }}
                />
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
