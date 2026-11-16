'use client'

import { useEffect, useState } from 'react'
import { useParams } from 'next/navigation'
import { useSelector } from 'react-redux'
import { selectAccessToken } from '@/lib/slices/authSlice'
import GameClient from './GameClient'
import AnalysisStatusBanner, { GameJobStatus } from '@/components/AnalysisStatusBanner'

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL

interface Game {
  id: number
  pgn?: string
  fen?: string
  url?: string
  created_at: string
  analyses?: any[]
  relabelled?: boolean
  outdated_format?: boolean
  job?: GameJobStatus | null
}

// Helper function to extract game title from PGN
const getGameTitle = (game: Game): string => {
  if (game.pgn) {
    // Extract player names from PGN headers
    const whiteMatch = game.pgn.match(/\[White "([^"]+)"\]/)
    const blackMatch = game.pgn.match(/\[Black "([^"]+)"\]/)
    
    if (whiteMatch && blackMatch) {
      const white = whiteMatch[1]
      const black = blackMatch[1]
      return `${white} vs ${black}`
    }
    
    // If we have one player name
    if (whiteMatch) return `${whiteMatch[1]}'s Game`
    if (blackMatch) return `${blackMatch[1]}'s Game`
  }
  
  // If we have a URL, try to extract site info
  if (game.url) {
    if (game.url.includes('chess.com')) return 'Chess.com Game'
    if (game.url.includes('lichess.org')) return 'Lichess Game'
  }
  
  // Fallback to a more descriptive default
  return 'Chess Game Analysis'
}

export default function GamePage() {
  const params = useParams()
  const gameId = params.id as string
  const accessToken = useSelector(selectAccessToken)
  const [game, setGame] = useState<Game | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  // Bumped to reload the game after a (re-)analysis finishes.
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    const fetchGame = async () => {
      if (!gameId || !accessToken) {
        setLoading(false)
        return
      }

      try {
        setLoading(true)
        const response = await fetch(`${API_BASE}/api/games/public/${gameId}`, {
          headers: {
            'Content-Type': 'application/json',
          },
          credentials: 'include',
        })
        
        if (!response.ok) {
          throw new Error('Failed to fetch game')
        }
        
        const data = await response.json()
        setGame(data)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to fetch game')
      } finally {
        setLoading(false)
      }
    }

    fetchGame()
  }, [gameId, accessToken, reloadKey])

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mx-auto"></div>
          <p className="mt-4 text-gray-600">Loading game...</p>
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-center">
          <div className="text-red-600 text-6xl mb-4">⚠️</div>
          <h1 className="text-2xl font-bold text-gray-900 mb-2">Error Loading Game</h1>
          <p className="text-gray-600">{error}</p>
        </div>
      </div>
    )
  }

  if (!game) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-center">
          <div className="text-gray-600 text-6xl mb-4">❓</div>
          <h1 className="text-2xl font-bold text-gray-900 mb-2">Game Not Found</h1>
          <p className="text-gray-600">The requested game could not be found.</p>
        </div>
      </div>
    )
  }

  return (
    <div className="container mx-auto px-4 py-8">
      <div className="mb-6">
        <h1 className="text-3xl font-bold text-white mb-2">
          {getGameTitle(game)}
        </h1>
        <p className="text-gray-600">
          Created: {new Date(game.created_at).toLocaleDateString()}
        </p>
        {game.url && (
          <a
            href={game.url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-blue-600 hover:text-blue-800 text-sm"
          >
            View Original Game
          </a>
        )}
      </div>

      <AnalysisStatusBanner
        key={`${game.id}-${reloadKey}`}
        gameId={game.id}
        accessToken={accessToken}
        relabelled={game.relabelled}
        outdatedFormat={game.outdated_format}
        job={game.job}
        onAnalysisDone={() => setReloadKey((k) => k + 1)}
      />

      <GameClient game={game} />
    </div>
  )
}
