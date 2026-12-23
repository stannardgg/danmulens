import { Flame } from 'lucide-react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { DensityBucket, HighlightMoment } from '../api/types'

interface DensityChartProps {
  buckets: DensityBucket[]
  highlights: HighlightMoment[]
  onSeek: (sec: number) => void
}

function PeakDot(props: any) {
  const { cx, cy, payload } = props
  if (!payload?.is_highlight || cx === undefined || cy === undefined) return null
  return (
    <circle
      cx={cx}
      cy={cy}
      r={4.5}
      fill="#E11D48"
      stroke="#FFFFFF"
      strokeWidth={1.8}
      className="cursor-pointer"
    />
  )
}

export function DensityChart({ buckets, highlights, onSeek }: DensityChartProps) {
  if (!buckets.length) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white p-4 text-center text-xs text-slate-500">
        暂无弹幕时间轴密度数据
      </div>
    )
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex items-center justify-between gap-2 mb-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">弹幕加权密度与高能波峰</h3>
          <p className="text-xs text-slate-500">
            红点标记 Z-score ≥ 1.8 的高能爆发区间，点击曲线任意处可跳转定位
          </p>
        </div>
        {highlights.length > 0 && (
          <span className="inline-flex items-center gap-1 rounded-md bg-rose-50 px-2 py-1 text-xs font-medium text-rose-700 border border-rose-200">
            <Flame className="h-3.5 w-3.5" />
            {highlights.length} 处高能峰值
          </span>
        )}
      </div>

      <div className="h-44 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart
            data={buckets}
            margin={{ top: 8, right: 8, left: -18, bottom: 0 }}
            onClick={(state: any) => {
              const pt = state?.activePayload?.[0]?.payload as DensityBucket | undefined
              if (pt) onSeek(pt.start_sec)
            }}
          >
            <defs>
              <linearGradient id="dlDensityFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#0284C7" stopOpacity={0.28} />
                <stop offset="95%" stopColor="#0284C7" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
            <XAxis
              dataKey="label"
              tick={{ fontSize: 11, fill: '#64748B' }}
              tickLine={false}
              axisLine={{ stroke: '#E2E8F0' }}
              minTickGap={24}
            />
            <YAxis
              tick={{ fontSize: 11, fill: '#64748B' }}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null
                const b = payload[0].payload as DensityBucket
                return (
                  <div className="max-w-[260px] rounded-md border border-slate-200 bg-white p-2.5 shadow-md text-xs">
                    <div className="flex items-center justify-between gap-3 font-medium text-slate-900">
                      <span className="font-mono-code">{b.label}</span>
                      <span className={b.is_highlight ? 'text-rose-600' : 'text-sky-700'}>
                        热度 {b.weighted_count} (Z={b.z_score})
                      </span>
                    </div>
                    {b.top_danmaku.length > 0 && (
                      <ul className="mt-1.5 space-y-1 border-t border-slate-100 pt-1.5 text-slate-600">
                        {b.top_danmaku.map((d, i) => (
                          <li key={i} className="truncate">
                            “{d.text}”
                            {d.repeat_count > 1 && (
                              <span className="ml-1 font-mono-code font-semibold text-amber-600">
                                x{d.repeat_count}
                              </span>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )
              }}
            />
            <Area
              type="monotone"
              dataKey="weighted_count"
              stroke="#0284C7"
              strokeWidth={2}
              fill="url(#dlDensityFill)"
              dot={<PeakDot />}
              activeDot={{ r: 5, fill: '#0284C7', stroke: '#fff', strokeWidth: 2 }}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>

      {highlights.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5 border-t border-slate-100 pt-2.5">
          {highlights.slice(0, 6).map((h) => (
            <button
              key={h.start_sec}
              type="button"
              onClick={() => onSeek(h.start_sec)}
              className="inline-flex items-center gap-1.5 rounded-md border border-rose-200 bg-rose-50/70 px-2 py-1 text-xs text-rose-800 hover:bg-rose-100 transition-colors"
            >
              <span className="font-mono-code font-semibold tabular-nums">[{h.timecode}]</span>
              <span className="max-w-[140px] truncate">
                {h.top_danmaku[0]?.text || '高能波峰'}
              </span>
              <span className="font-mono-code text-[11px] text-rose-600">x{h.weighted_count}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
