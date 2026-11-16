'use client'

import React, { useState, useRef, useEffect } from 'react'
import { useSelector } from 'react-redux'
import { selectUser, selectAccessToken } from '@/lib/slices/authSlice'
import { friendlyErrorMessage } from '@/lib/api'
import { progressDescription, requeueAnalysis, streamJobProgress } from '@/lib/analysisJobs'

interface GameInputProps {
  onGameSubmitted?: (gameId: number) => void
  onProgressUpdate?: () => void // New callback to refresh game history
  onSubmittingStateChange?: (isSubmitting: boolean) => void // New callback for submitting state
}

export default function GameInput({ onGameSubmitted, onProgressUpdate, onSubmittingStateChange }: GameInputProps) {
  const [pgn, setPgn] = useState('')
  const [fen, setFen] = useState('')
  const [url, setUrl] = useState('')
  // Optional rating override. Empty = auto: each side uses its own PGN rating (WhiteElo/BlackElo), else 1500.
  const [playerElo, setPlayerElo] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [analysisProgress, setAnalysisProgress] = useState<{
    current: number
    total: number
    percentage: number
    description: string
  } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  // Game whose analysis failed, so the error banner can offer Retry.
  const [failedGameId, setFailedGameId] = useState<number | null>(null)
  const closeStreamRef = useRef<(() => void) | null>(null)
  const user = useSelector(selectUser)
  const accessToken = useSelector(selectAccessToken)

  // Cleanup effect
  useEffect(() => {
    return () => {
      // Close the progress stream on unmount
      closeStreamRef.current?.()
    }
  }, [])

  // Notify parent about submitting state changes
  useEffect(() => {
    if (onSubmittingStateChange) {
      onSubmittingStateChange(isSubmitting)
    }
  }, [isSubmitting, onSubmittingStateChange])

  // Stream a queued analysis's progress until it's done or fails
  const streamProgressUpdates = (sessionId: string, gameId: number) => {
    closeStreamRef.current?.()
    let queuedSince: number | null = null
    let finished = false

    const finish = () => {
      finished = true
      clearTimeout(timeout)
      setAnalysisProgress(null)
      setIsSubmitting(false)
    }

    closeStreamRef.current = streamJobProgress(sessionId, {
      onProgress: (event) => {
        if (event.status === 'queued') {
          queuedSince = queuedSince ?? Date.now()
        } else {
          queuedSince = null
        }
        setAnalysisProgress({
          current: event.current || 0,
          total: event.total || 1,
          percentage: event.percentage || 0,
          description: progressDescription(event, queuedSince),
        })
      },
      onDone: () => {
        finish()
        setSuccess('Game analyzed successfully!')
        onProgressUpdate?.()
        onGameSubmitted?.(gameId)
      },
      onFailed: (message) => {
        finish()
        setFailedGameId(gameId)
        setError(`Analysis failed: ${message}`)
        onProgressUpdate?.()
      },
      onStreamError: (message) => {
        finish()
        setError(message)
      },
    })

    // Stop waiting after 10 minutes (queue wait + up to 3 attempts)
    const timeout = setTimeout(() => {
      if (!finished) {
        closeStreamRef.current?.()
        finish()
        setError('Analysis is taking longer than expected - please check your game history')
      }
    }, 600000)
  }

  const retryFailedAnalysis = async () => {
    if (!failedGameId || !accessToken) return
    const gameId = failedGameId
    setError(null)
    setFailedGameId(null)
    setIsSubmitting(true)
    try {
      const sessionId = await requeueAnalysis(gameId, accessToken)
      streamProgressUpdates(sessionId, gameId)
    } catch (err) {
      setIsSubmitting(false)
      setFailedGameId(gameId)
      setError(err instanceof Error ? err.message : 'Could not restart the analysis')
    }
  }

  // Function to poll analysis completion for PGN games (fallback)
  const pollAnalysisCompletion = async (gameId: number) => {
    let pollCount = 0
    const maxPolls = 60 // 3 minutes max (60 * 3s = 180s)
    
    const pollInterval = setInterval(async () => {
      pollCount++
      
      try {
        const response = await fetch(
          `${process.env.NEXT_PUBLIC_API_BASE_URL}/api/games/${gameId}`, 
          {
            headers: {
              'Authorization': `Bearer ${accessToken}`,
            },
            credentials: 'include',
          }
        )
        
        if (response.ok) {
          await response.json() // Just to consume the response
          
          // Check if analysis exists (game has been analyzed)
          const analysisResponse = await fetch(
            `${process.env.NEXT_PUBLIC_API_BASE_URL}/api/games/public/${gameId}`
          )
          
          if (analysisResponse.ok) {
            const publicData = await analysisResponse.json()
            
            if (publicData.analysis) {
              // Analysis is complete
              clearInterval(pollInterval)
              setIsSubmitting(false)
              setSuccess('Game analyzed successfully!')
              
              // Refresh game history
              if (onProgressUpdate) {
                onProgressUpdate()
              }
              
              // Call completion callback
              if (onGameSubmitted) {
                onGameSubmitted(gameId)
              }
              return
            }
          }
        }
      } catch (error) {
        console.error('Error polling completion:', error)
      }
      
      // Timeout after max polls
      if (pollCount >= maxPolls) {
        clearInterval(pollInterval)
        setIsSubmitting(false)
        setError('Analysis took longer than expected - please check your game history')
      }
    }, 3000) // Poll every 3 seconds
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    
    if (!user || !accessToken) {
      setError('Please log in to submit games')
      return
    }

    if (!pgn && !fen && !url) {
      setError('Please provide at least one of: PGN, FEN, or URL')
      return
    }

    const eloText = playerElo.trim()
    const eloOverride = eloText === '' ? null : Number(eloText)
    if (eloOverride !== null && (!Number.isInteger(eloOverride) || eloOverride < 100 || eloOverride > 3500)) {
      setError('Rating must be a whole number between 100 and 3500, or left empty')
      return
    }

    setIsSubmitting(true)
    setError(null)
    setFailedGameId(null)
    setSuccess(null)
    setAnalysisProgress(null)

    try {
      // ALL PGN games get comprehensive analysis with progress tracking
      // FEN and URL get simple analysis without progress
      const isPgnAnalysis = pgn && !fen && !url
      const endpoint = isPgnAnalysis ? '/api/games/analyze/comprehensive' : '/api/games/analyze'
      
      const response = await fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL}${endpoint}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${accessToken}`,
        },
        credentials: 'include',
        body: JSON.stringify({
          pgn: pgn || undefined,
          fen: fen || undefined,
          url: url || undefined,
          ...(eloOverride !== null && { player_elo: eloOverride }), // Omitted = auto from PGN
        }),
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: 'Failed to submit game' }))
        throw new Error(
          friendlyErrorMessage(response.status, errorData.detail, response.headers.get('retry-after'))
        )
      }

      const data = await response.json()
      
      // Clear form
      setPgn('')
      setFen('')
      setUrl('')
      setPlayerElo('')
      
      if (isPgnAnalysis && data.progress_session_id) {
        // For PGN analysis, start streaming progress updates
        streamProgressUpdates(data.progress_session_id, data.game_id)
      } else if (isPgnAnalysis && data.game_id) {
        // Fallback to polling if no progress session ID
        pollAnalysisCompletion(data.game_id)
      } else {
        // For FEN/URL analysis, complete immediately (no progress needed)
        setIsSubmitting(false)
        setSuccess('Game submitted successfully!')
        
        // Refresh game history
        if (onProgressUpdate) {
          onProgressUpdate()
        }
        
        // Call callback if provided
        if (onGameSubmitted && data.game_id) {
          onGameSubmitted(data.game_id)
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit game')
      setIsSubmitting(false)
      setAnalysisProgress(null)
    }
  }

  if (!user) {
    return (
      <div className="p-4">
        <p className="text-gray-500">Please log in to submit games for analysis.</p>
      </div>
    )
  }

  return (
    <div className="p-4">
      <h2 className="text-xl font-semibold mb-4">Submit Game for Analysis</h2>
      
      {error && (
        <div className="bg-red-100 border border-red-400 text-red-700 px-4 py-3 rounded mb-4 flex items-center justify-between gap-3">
          <span>{error}</span>
          {failedGameId && (
            <button
              type="button"
              onClick={retryFailedAnalysis}
              className="shrink-0 px-3 py-1 text-sm font-medium text-white bg-red-600 hover:bg-red-700 rounded"
            >
              Retry
            </button>
          )}
        </div>
      )}
      
      {success && (
        <div className="bg-green-100 border border-green-400 text-green-700 px-4 py-3 rounded mb-4">
          {success}
        </div>
      )}

      {/* Progress bar for PGN analysis */}
      {analysisProgress && (
        <div className="bg-blue-50 border border-blue-200 text-blue-800 px-4 py-3 rounded mb-4">
          <div className="flex items-center justify-between mb-2">
            <span className="text-sm font-medium">{analysisProgress.description}</span>
            <span className="text-sm">{analysisProgress.percentage}%</span>
          </div>
          <div className="w-full bg-blue-200 rounded-full h-2">
            <div 
              className="bg-blue-600 h-2 rounded-full transition-all duration-300 ease-out" 
              style={{ width: `${analysisProgress.percentage}%` }}
            ></div>
          </div>
          <div className="text-xs text-blue-600 mt-1">
            {analysisProgress.current} of {analysisProgress.total} positions analyzed
          </div>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label htmlFor="pgn" className="block text-sm font-medium text-gray-700 mb-2">
            PGN (Portable Game Notation)
          </label>
          <textarea
            id="pgn"
            value={pgn}
            onChange={(e) => setPgn(e.target.value)}
            placeholder="1. e4 e5 2. Nf3 Nc6 3. Bb5..."
            className="w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500"
            rows={4}
            disabled={isSubmitting}
          />
          <p className="text-xs text-gray-500 mt-1">
            Paste the full PGN of your game here
          </p>
        </div>

        <div>
          <label htmlFor="fen" className="block text-sm font-medium text-gray-700 mb-2">
            FEN (Forsyth-Edwards Notation)
          </label>
          <input
            type="text"
            id="fen"
            value={fen}
            onChange={(e) => setFen(e.target.value)}
            placeholder="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
            className="w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500"
            disabled={isSubmitting}
          />
          <p className="text-xs text-gray-500 mt-1">
            Enter a specific position in FEN notation
          </p>
        </div>

        <div>
          <label htmlFor="url" className="block text-sm font-medium text-gray-700 mb-2">
            Game URL
          </label>
          <input
            type="url"
            id="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://www.chess.com/game/..."
            className="w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500"
            disabled={isSubmitting}
          />
          <p className="text-xs text-gray-500 mt-1">
            Link to a game on Lichess, Chess.com, or other chess platforms
          </p>
        </div>

        <div>
          <label htmlFor="playerElo" className="block text-sm font-medium text-gray-700 mb-2">
            Rating override (optional)
          </label>
          <input
            type="number"
            id="playerElo"
            value={playerElo}
            onChange={(e) => setPlayerElo(e.target.value)}
            min="100"
            max="3500"
            step="1"
            className="w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500"
            placeholder="Auto (from PGN)"
            disabled={isSubmitting}
          />
          <p className="text-xs text-gray-500 mt-1">
            Leave empty to rate each player by their own rating from the PGN (WhiteElo/BlackElo), or 1500 if missing.
            A number here overrides the rating for both players.
          </p>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={isSubmitting}
            className="bg-blue-600 text-white px-4 py-2 rounded-md hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed min-w-[140px]"
          >
            {isSubmitting ? 'Analyzing...' : 'Submit for Analysis'}
          </button>
        </div>
      </form>
    </div>
  )
}
