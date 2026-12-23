import { useEffect, useMemo, useRef, useState } from 'react'
import { Eye, EyeOff, Film, Volume2 } from 'lucide-react'
import { formatDuration } from '../api/client'
import type { CleanedDanmakuItem } from '../api/types'

interface DanmakuVideoPlayerProps {
  taskId: string
  hasVideo: boolean
  hasAudio: boolean
  durationSec: number
  danmaku: CleanedDanmakuItem[]
  seekRequest: { sec: number; nonce: number } | null
  onTimeUpdate?: (sec: number) => void
}

export function DanmakuVideoPlayer({
  taskId,
  hasVideo,
  hasAudio,
  durationSec,
  danmaku,
  seekRequest,
  onTimeUpdate,
}: DanmakuVideoPlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const [currentTime, setCurrentTime] = useState(0)
  const [showOverlay, setShowOverlay] = useState(true)

  useEffect(() => {
    if (!seekRequest) return
    const target = Math.max(0, seekRequest.sec)
    setCurrentTime(target)
    if (videoRef.current) {
      videoRef.current.currentTime = target
      videoRef.current.play().catch(() => {})
    } else if (audioRef.current) {
      audioRef.current.currentTime = target
      audioRef.current.play().catch(() => {})
    }
  }, [seekRequest])

  // Select active danmaku in [currentTime - 4.5s, currentTime + 0.3s] for lightweight live overlay
  const activeDanmaku = useMemo(() => {
    if (!showOverlay || danmaku.length === 0) return []
    const windowStart = currentTime - 4.5
    const windowEnd = currentTime + 0.3
    const hits: CleanedDanmakuItem[] = []
    for (let i = 0; i < danmaku.length; i++) {
      const dm = danmaku[i]
      if (dm.time_sec > windowEnd) break
      if (dm.time_sec >= windowStart) {
        hits.push(dm)
      }
    }
    return hits.slice(-14)
  }, [danmaku, currentTime, showOverlay])

  if (!hasVideo && hasAudio) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2 text-sm font-medium text-slate-800">
            <Volume2 className="h-4 w-4 text-sky-600" />
            轻量化音轨播放器（省空间模式）
          </div>
          <span className="font-mono-code text-xs text-slate-500 tabular-nums">
            {formatDuration(currentTime)} / {formatDuration(durationSec)}
          </span>
        </div>
        <audio
          ref={audioRef}
          controls
          src={`/api/v1/tasks/${taskId}/media/audio`}
          onTimeUpdate={(e) => {
            const t = e.currentTarget.currentTime
            setCurrentTime(t)
            onTimeUpdate?.(t)
          }}
          className="w-full"
        />
      </div>
    )
  }

  if (!hasVideo) {
    return (
      <div className="rounded-lg border border-slate-200 bg-slate-900 text-slate-100 p-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Film className="h-4 w-4 text-sky-400" />
            <span className="text-sm font-medium">仅弹幕 / 轻量分析视图</span>
          </div>
          <span className="font-mono-code text-xs text-sky-300 tabular-nums">
            定位时间点：{formatDuration(currentTime)} / {formatDuration(durationSec)}
          </span>
        </div>
        <p className="mt-1.5 text-xs text-slate-400">
          未下载本地视频文件（或已清理原视频以释放磁盘）。点击下方密度波峰或报告中的时间戳，可同步定位对应时段的弹幕。
        </p>
        {activeDanmaku.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5 border-t border-slate-800 pt-2.5">
            {activeDanmaku.slice(0, 8).map((d, idx) => (
              <span
                key={`${d.time_sec}-${idx}`}
                className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-200"
              >
                <span>{d.text}</span>
                {d.repeat_count > 1 && (
                  <span className="font-mono-code text-[11px] font-semibold text-amber-400">
                    x{d.repeat_count}
                  </span>
                )}
              </span>
            ))}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="overflow-hidden rounded-lg border border-slate-200 bg-slate-950">
      <div className="relative aspect-video w-full bg-black">
        <video
          ref={videoRef}
          controls
          playsInline
          src={`/api/v1/tasks/${taskId}/media/video`}
          onTimeUpdate={(e) => {
            const t = e.currentTarget.currentTime
            setCurrentTime(t)
            onTimeUpdate?.(t)
          }}
          className="h-full w-full"
        />

        {showOverlay && activeDanmaku.length > 0 && (
          <div className="pointer-events-none absolute inset-x-0 top-2 bottom-12 overflow-hidden px-3">
            {activeDanmaku.map((dm, idx) => {
              const track = idx % 7
              const elapsed = Math.max(0, currentTime - dm.time_sec)
              const progress = Math.min(1, elapsed / 4.5)
              const leftPct = dm.mode === 5 || dm.mode === 4 ? 50 : 95 - progress * 92
              return (
                <div
                  key={`${dm.time_sec}-${dm.text}-${idx}`}
                  style={{
                    top: `${track * 13 + 3}%`,
                    left: `${leftPct}%`,
                    transform: dm.mode === 5 || dm.mode === 4 ? 'translateX(-50%)' : undefined,
                    color: dm.color && dm.color !== '#000000' ? dm.color : '#FFFFFF',
                    textShadow: '0 1px 3px rgba(0,0,0,0.92), 0 0 1px rgba(0,0,0,0.95)',
                  }}
                  className="absolute whitespace-nowrap text-xs sm:text-sm font-medium tracking-tight"
                >
                  {dm.text}
                  {dm.repeat_count > 1 && (
                    <span className="ml-1 rounded bg-amber-500/85 px-1 text-[10px] font-mono-code font-bold text-slate-950">
                      x{dm.repeat_count}
                    </span>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      <div className="flex items-center justify-between bg-slate-900 px-3 py-2 text-xs text-slate-300">
        <span className="font-mono-code tabular-nums">
          {formatDuration(currentTime)} / {formatDuration(durationSec)}
        </span>
        <button
          type="button"
          onClick={() => setShowOverlay((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded px-2 py-1 text-xs font-medium text-slate-200 hover:bg-slate-800"
        >
          {showOverlay ? <Eye className="h-3.5 w-3.5 text-sky-400" /> : <EyeOff className="h-3.5 w-3.5 text-slate-500" />}
          {showOverlay ? '清洗弹幕已挂载' : '弹幕已隐藏'}
        </button>
      </div>
    </div>
  )
}
