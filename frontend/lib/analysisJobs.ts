// Client helpers for queued full-game analyses (job queue, see backend issue #8).

import { store } from './store'
import { selectAccessToken } from './slices/authSlice'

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

/**
 * Subscribe to a job's progress stream. Returns a function that closes it.
 *
 * The stream is owner-only, and EventSource can't send an Authorization header,
 * so this reads the Server-Sent Events stream with fetch() + a body reader.
 */
export function streamJobProgress(
  sessionId: string,
  handlers: JobProgressHandlers,
  accessToken?: string | null
): () => void {
  const controller = new AbortController()
  let closed = false
  const close = () => {
    closed = true
    controller.abort()
  }
  const lostConnection = 'Progress streaming connection lost. Please check your game history for results.'

  // Returns true when the stream should stop.
  const handleEvent = (data: string): boolean => {
    let event: JobProgressEvent
    try {
      event = JSON.parse(data)
    } catch {
      return false
    }
    if (event.error) {
      handlers.onStreamError?.(event.error)
      return true
    }
    if (event.status === 'failed') {
      handlers.onFailed?.(event.failure || 'Analysis failed')
      return true
    }
    handlers.onProgress?.(event)
    if (event.completed) {
      handlers.onDone?.(event)
      return true
    }
    return false
  }

  const run = async () => {
    const token = accessToken ?? selectAccessToken(store.getState())
    let response: Response
    try {
      response = await fetch(`${API_BASE}/api/games/progress/${sessionId}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        credentials: 'include',
        signal: controller.signal,
      })
    } catch {
      if (!closed) handlers.onStreamError?.(lostConnection)
      return
    }
    if (!response.ok || !response.body) {
      if (!closed) {
        handlers.onStreamError?.(
          response.status === 401
            ? 'Your session expired. Please sign in again.'
            : response.status === 404
              ? 'Analysis not found.'
              : lostConnection
        )
      }
      return
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    try {
      while (!closed) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        // SSE events are separated by a blank line; each "data:" line is the payload.
        let sep: number
        while ((sep = buffer.indexOf('\n\n')) !== -1) {
          const rawEvent = buffer.slice(0, sep)
          buffer = buffer.slice(sep + 2)
          const data = rawEvent
            .split('\n')
            .filter((line) => line.startsWith('data:'))
            .map((line) => line.slice(5).trimStart())
            .join('\n')
          if (data && handleEvent(data)) {
            close()
            return
          }
        }
      }
    } catch {
      if (!closed) handlers.onStreamError?.(lostConnection)
      return
    }
    // Stream ended without a final event.
    if (!closed) handlers.onStreamError?.(lostConnection)
  }

  void run()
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
