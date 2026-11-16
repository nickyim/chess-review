'use client'

import { useEffect, useRef, useState } from 'react'
import { progressDescription, requeueAnalysis, streamJobProgress } from '@/lib/analysisJobs'

export interface GameJobStatus {
  status: 'queued' | 'running' | 'failed'
  progress_session_id: string
  error?: string | null
}

interface Props {
  gameId: number
  accessToken: string | null
  relabelled?: boolean
  outdatedFormat?: boolean
  job?: GameJobStatus | null
  // Called when a running/retried analysis finishes, so the page can reload the game.
  onAnalysisDone: () => void
}

/**
 * Notes above a game's analysis:
 * - analysis queued/running (with live progress), or failed (with Retry)
 * - analyzed with an older version (Re-analyze)
 * - labels recomputed with newer rules (beta-only note)
 */
export default function AnalysisStatusBanner({ gameId, accessToken, relabelled, outdatedFormat, job, onAnalysisDone }: Props) {
  const [sessionId, setSessionId] = useState<string | null>(
    job && job.status !== 'failed' ? job.progress_session_id : null
  )
  const [progressText, setProgressText] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(job?.status === 'failed' ? job.error || 'Analysis failed' : null)
  const [actionError, setActionError] = useState<string | null>(null)
  const onDoneRef = useRef(onAnalysisDone)
  onDoneRef.current = onAnalysisDone

  useEffect(() => {
    if (!sessionId) return
    let queuedSince: number | null = null
    setProgressText('Starting analysis...')
    return streamJobProgress(sessionId, {
      onProgress: (event) => {
        queuedSince = event.status === 'queued' ? queuedSince ?? Date.now() : null
        const text = progressDescription(event, queuedSince)
        setProgressText(event.status === 'running' ? `${text} (${event.percentage}%)` : text)
      },
      onDone: () => {
        setSessionId(null)
        setProgressText(null)
        onDoneRef.current()
      },
      onFailed: (message) => {
        setSessionId(null)
        setProgressText(null)
        setFailure(message)
      },
      onStreamError: () => {
        setSessionId(null)
        setProgressText(null)
      },
    })
  }, [sessionId])

  const startAnalysis = async () => {
    if (!accessToken) {
      setActionError('Sign in to analyze this game')
      return
    }
    setActionError(null)
    setFailure(null)
    try {
      setSessionId(await requeueAnalysis(gameId, accessToken))
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not start the analysis')
    }
  }

  const button = (label: string) => (
    <button
      type="button"
      onClick={startAnalysis}
      className="shrink-0 px-3 py-1 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded"
    >
      {label}
    </button>
  )

  return (
    <div className="space-y-2 mb-4">
      {progressText && (
        <div className="bg-blue-50 border border-blue-200 text-blue-800 px-4 py-2 rounded text-sm">
          {progressText}
        </div>
      )}
      {failure && !progressText && (
        <div className="bg-red-100 border border-red-400 text-red-700 px-4 py-2 rounded flex items-center justify-between gap-3 text-sm">
          <span>Analysis failed: {failure}</span>
          {button('Retry')}
        </div>
      )}
      {outdatedFormat && !progressText && !failure && (
        <div className="bg-yellow-50 border border-yellow-300 text-yellow-800 px-4 py-2 rounded flex items-center justify-between gap-3 text-sm">
          <span>Analyzed with an older version.</span>
          {button('Re-analyze')}
        </div>
      )}
      {relabelled && (
        // Beta-only: remove once classification tuning settles.
        <div className="bg-gray-100 border border-gray-300 text-gray-700 px-4 py-2 rounded text-xs">
          Labels updated with newer rules.
        </div>
      )}
      {actionError && <div className="text-red-600 text-sm">{actionError}</div>}
    </div>
  )
}
