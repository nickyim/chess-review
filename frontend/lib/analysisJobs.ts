// Client helpers for queued full-game analyses (job queue, see backend issue #8).

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000'

// Show "Queued — position N" only if the wait lasts longer than this.
export const QUEUE_NOTICE_DELAY_MS = 3000

export interface JobProgressEvent {
  status?: 'queued' | 'running' | 'done' | 'failed'
  game_id?: number
  current: number
  total: number
  percentage: number
  description: string
  completed: boolean
  queue_position?: number | null
  failure?: string | null
  error?: string // stream-level error, e.g. unknown session
}

export interface JobProgressHandlers {
  onProgress?: (event: JobProgressEvent) => void
  onDone?: (event: JobProgressEvent) => void
  onFailed?: (message: string) => void
  onStreamError?: (message: string) => void
}

/** Subscribe to a job's progress stream. Returns a function that closes it. */
export function streamJobProgress(sessionId: string, handlers: JobProgressHandlers): () => void {
  const source = new EventSource(`${API_BASE}/api/games/progress/${sessionId}`)
  const close = () => source.close()

  source.onmessage = (message) => {
    let event: JobProgressEvent
    try {
      event = JSON.parse(message.data)
    } catch {
      return
    }
    if (event.error) {
      close()
      handlers.onStreamError?.(event.error)
      return
    }
    if (event.status === 'failed') {
      close()
      handlers.onFailed?.(event.failure || 'Analysis failed')
      return
    }
    handlers.onProgress?.(event)
    if (event.completed) {
      close()
      handlers.onDone?.(event)
    }
  }
  source.onerror = () => {
    close()
    handlers.onStreamError?.('Progress streaming connection lost. Please check your game history for results.')
  }
  return close
}

/** Queue a new analysis of an existing game (Retry / Re-analyze). Returns the new progress session id. */
export async function requeueAnalysis(gameId: number, accessToken: string): Promise<string> {
  const response = await fetch(`${API_BASE}/api/games/${gameId}/analyze`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${accessToken}` },
    credentials: 'include',
  })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(body.detail || 'Could not start the analysis')
  }
  return body.progress_session_id
}

/** Human-readable status line for a progress event, honouring the queue-notice delay. */
export function progressDescription(event: JobProgressEvent, queuedSince: number | null): string {
  if (event.status === 'queued') {
    const waitedLongEnough = queuedSince !== null && Date.now() - queuedSince >= QUEUE_NOTICE_DELAY_MS
    if (waitedLongEnough && event.queue_position) {
      return `Queued — position ${event.queue_position} in line`
    }
    return 'Starting analysis...'
  }
  return event.description || 'Processing...'
}
