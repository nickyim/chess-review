'use client'

import React, { useState, useEffect } from 'react'
import { useSelector } from 'react-redux'
import { useRouter } from 'next/navigation'
import { selectUser, selectAccessToken } from '@/lib/slices/authSlice'

interface Game {
  id: number
  pgn?: string
  fen?: string
  url?: string
  created_at: string
}

// Helper function to generate descriptive game labels
const getGameLabel = (game: Game): string => {
  if (game.pgn) {
    // Try to extract opening from PGN
    const moves = game.pgn.match(/\d+\.\s*([a-zA-Z][a-zA-Z0-9+#=\-x]*)/g)
    if (moves && moves.length >= 2) {
      const firstMoves = moves.slice(0, 3).map(move => 
        move.replace(/\d+\.\s*/, '').trim()
      ).join(' ')
      return `PGN Game: ${firstMoves}...`
    }
    return 'PGN Game'
  }
  
  if (game.fen) {
    return 'FEN Position'
  }
  
  if (game.url) {
    // Extract domain from URL for better labeling
    try {
      const domain = new URL(game.url).hostname.replace('www.', '')
      return `Game from ${domain}`
    } catch {
      return 'External Game'
    }
  }
  
  return `Analysis #${game.id}`
}

export default function GameHistory() {
  const [games, setGames] = useState<Game[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const user = useSelector(selectUser)
  const accessToken = useSelector(selectAccessToken)
  const router = useRouter()

  useEffect(() => {
    const fetchGames = async () => {
      if (!user || !accessToken) {
        setLoading(false)
        return
      }

      try {
        setLoading(true)
        const response = await fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL}/api/games`, {
          headers: {
            'Authorization': `Bearer ${accessToken}`,
            'Content-Type': 'application/json',
          },
          credentials: 'include',
        })
        
        if (!response.ok) {
          throw new Error('Failed to fetch games')
        }
        
        const data = await response.json()
        // The backend returns { games: [...] }, so we need data.games
        setGames(data.games || [])
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to fetch games')
      } finally {
        setLoading(false)
      }
    }

    fetchGames()
  }, [user, accessToken])

  if (!user) {
    return (
      <div className="p-4">
        <p className="text-gray-500">Please log in to view your game history.</p>
      </div>
    )
  }

  if (loading) {
    return (
      <div className="p-4">
        <p className="text-gray-500">Loading games...</p>
      </div>
    )
  }

  if (error) {
    return (
      <div className="p-4">
        <p className="text-red-500">Error: {error}</p>
      </div>
    )
  }

  if (games.length === 0) {
    return (
      <div className="p-4">
        <p className="text-gray-500">No games found. Start analyzing to see your history!</p>
      </div>
    )
  }

  return (
    <div className="p-4">
      <h2 className="text-xl font-semibold mb-4">Game History</h2>
      <div className="space-y-4">
        {games.map((game) => (
          <div 
            key={game.id} 
            className="border rounded-lg p-4 hover:bg-gray-50 cursor-pointer transition-colors"
            onClick={() => router.push(`/games/${game.id}`)}
          >
            <div className="flex justify-between items-start">
              <div className="flex-1">
                <p className="font-medium">
                  {getGameLabel(game)}
                </p>
                {game.fen && (
                  <p className="text-sm text-gray-600 mt-1">
                    Position: {game.fen.slice(0, 30)}...
                  </p>
                )}
                <p className="text-xs text-gray-500 mt-1">
                  Analyzed: {new Date(game.created_at).toLocaleDateString()}
                </p>
              </div>
              <div className="flex items-center space-x-2">
                {game.url && (
                  <a
                    href={game.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-blue-600 hover:text-blue-800 text-sm"
                    onClick={(e) => e.stopPropagation()} // Prevent triggering the game navigation
                  >
                    View Original
                  </a>
                )}
                <span className="text-xs text-gray-400">
                  Click to analyze
                </span>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
