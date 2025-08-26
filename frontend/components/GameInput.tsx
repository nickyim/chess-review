'use client'

import React, { useState } from 'react'
import { useSelector } from 'react-redux'
import { selectUser, selectAccessToken } from '@/lib/slices/authSlice'

interface GameInputProps {
  onGameSubmitted?: (gameId: number) => void
}

export default function GameInput({ onGameSubmitted }: GameInputProps) {
  const [pgn, setPgn] = useState('')
  const [fen, setFen] = useState('')
  const [url, setUrl] = useState('')
  const [playerElo, setPlayerElo] = useState(1500)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const user = useSelector(selectUser)
  const accessToken = useSelector(selectAccessToken)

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

    setIsSubmitting(true)
    setError(null)
    setSuccess(null)

    try {
      // Determine which endpoint to use based on input type
      let endpoint = '/api/games/analyze'
      
      // Use comprehensive analysis for PGN games
      if (pgn && !fen && !url) {
        endpoint = '/api/games/analyze/comprehensive'
      }
      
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
          ...(playerElo !== 1500 && { player_elo: playerElo }), // Only send if user changed it
        }),
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: 'Failed to submit game' }))
        throw new Error(errorData.detail || 'Failed to submit game')
      }

      const data = await response.json()
      setSuccess('Game submitted successfully!')
      
      // Clear form
      setPgn('')
      setFen('')
      setUrl('')
      setPlayerElo(1500)
      
      // Call callback if provided
      if (onGameSubmitted && data.game_id) {
        onGameSubmitted(data.game_id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit game')
    } finally {
      setIsSubmitting(false)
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
        <div className="bg-red-100 border border-red-400 text-red-700 px-4 py-3 rounded mb-4">
          {error}
        </div>
      )}
      
      {success && (
        <div className="bg-green-100 border border-green-400 text-green-700 px-4 py-3 rounded mb-4">
          {success}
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
          />
          <p className="text-xs text-gray-500 mt-1">
            Link to a game on Lichess, Chess.com, or other chess platforms
          </p>
        </div>

        <div>
          <label htmlFor="playerElo" className="block text-sm font-medium text-gray-700 mb-2">
            Your Rating (optional - will auto-detect from PGN if available)
          </label>
          <input
            type="number"
            id="playerElo"
            value={playerElo}
            onChange={(e) => setPlayerElo(parseInt(e.target.value) || 1500)}
            min="800"
            max="3000"
            step="50"
            className="w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500"
            placeholder="1500"
          />
          <p className="text-xs text-gray-500 mt-1">
            Your chess rating helps calibrate move analysis. If your PGN contains rating info (WhiteElo/BlackElo), it will be used automatically.
          </p>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={isSubmitting}
            className="bg-blue-600 text-white px-4 py-2 rounded-md hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {isSubmitting ? 'Submitting...' : 'Submit for Analysis'}
          </button>
        </div>
      </form>
    </div>
  )
}
