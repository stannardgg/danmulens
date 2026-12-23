import { useEffect } from 'react'
import type { TaskStatus } from '../api/types'

export interface TaskProgressEvent {
  task_id: string
  status: TaskStatus
  progress: number
  stage_label: string
  error_message?: string | null
  title?: string
}

export function useTaskEvents(
  taskId: string | undefined,
  active: boolean,
  handlers: {
    onProgress?: (ev: TaskProgressEvent) => void
    onDone?: (ev: TaskProgressEvent) => void
    onError?: (ev: TaskProgressEvent) => void
    onLog?: (log: { level: string; stage: string; message: string; advice?: string }) => void
  }
) {
  useEffect(() => {
    if (!taskId || !active) return
    const es = new EventSource(`/api/v1/tasks/${taskId}/events`)

    const handleProgress = (e: MessageEvent) => {
      try {
        handlers.onProgress?.(JSON.parse(e.data))
      } catch {
        // ignore parse errors
      }
    }
    const handleDone = (e: MessageEvent) => {
      try {
        handlers.onDone?.(JSON.parse(e.data))
      } catch {
        // ignore
      }
      es.close()
    }
    const handleErr = (e: MessageEvent) => {
      try {
        handlers.onError?.(JSON.parse(e.data))
      } catch {
        // ignore
      }
      es.close()
    }
    const handleLog = (e: MessageEvent) => {
      try {
        handlers.onLog?.(JSON.parse(e.data))
      } catch {
        // ignore
      }
    }

    es.addEventListener('progress', handleProgress)
    es.addEventListener('done', handleDone)
    es.addEventListener('error', handleErr)
    es.addEventListener('cancelled', handleErr)
    es.addEventListener('log', handleLog)

    return () => {
      es.close()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [taskId, active])
}
