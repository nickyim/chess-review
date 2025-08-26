'use client'

import React, { useState, useEffect, forwardRef, useImperativeHandle, useCallback } from 'react'
import { useSelector } from 'react-redux'
import { useRouter } from 'next/navigation'
import { selectUser, selectAccessToken } from '@/lib/slices/authSlice'
import { gamesApi } from '@/lib/api'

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
    // Extract player names from PGN headers first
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
    
    // Fallback to showing opening moves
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
      if (domain.includes('chess.com')) return 'Chess.com Game'
      if (domain.includes('lichess.org')) return 'Lichess Game'
      return `Game from ${domain}`
    } catch {
      return 'External Game'
    }
  }
  
  return `Chess Analysis #${game.id}`
}

interface GameHistoryHandle {
  refreshGames: () => void
}

interface GameHistoryProps {
  isAnalyzing?: boolean
}

const GameHistory = forwardRef<GameHistoryHandle, GameHistoryProps>(({ isAnalyzing = false }, ref) => {
  const [games, setGames] = useState<Game[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [deleteModal, setDeleteModal] = useState<{ show: boolean; game: Game | null }>({ 
    show: false, 
    game: null 
  })
  const [deleting, setDeleting] = useState(false)
  const user = useSelector(selectUser)
  const accessToken = useSelector(selectAccessToken)
  const router = useRouter()

  const fetchGames = useCallback(async () => {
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
  }, [user, accessToken])

  // Expose refresh function through ref
  useImperativeHandle(ref, () => ({
    refreshGames: fetchGames
  }))

  useEffect(() => {
    fetchGames()
  }, [fetchGames])

  const handleDeleteGame = async (gameId: number) => {
    try {
      setDeleting(true)
      await gamesApi.deleteGame(gameId.toString())
      
      // Remove the game from the local state
      setGames(prev => prev.filter(game => game.id !== gameId))
      setDeleteModal({ show: false, game: null })
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Failed to delete game')
    } finally {
      setDeleting(false)
    }
  }

  const confirmDelete = (game: Game, e: React.MouseEvent) => {
    e.stopPropagation() // Prevent navigation to game
    setDeleteModal({ show: true, game })
  }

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
            className={`border rounded-lg p-4 transition-colors ${
              isAnalyzing 
                ? 'cursor-not-allowed opacity-60' 
                : 'hover:bg-gray-50 cursor-pointer'
            }`}
            onClick={() => !isAnalyzing && router.push(`/games/${game.id}`)}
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
                    onClick={(e) => e.stopPropagation()}
                  >
                    View Original
                  </a>
                )}
                <button
                  onClick={(e) => confirmDelete(game, e)}
                  disabled={isAnalyzing || deleting}
                  className="text-red-500 hover:text-red-700 p-1 rounded hover:bg-red-50 transition-colors disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:bg-transparent"
                  title={isAnalyzing ? "Cannot delete while analyzing" : "Delete game"}
                >
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                  </svg>
                </button>
                <span className="text-xs text-gray-400">
                  Click to analyze
                </span>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Delete Confirmation Modal */}
      {deleteModal.show && deleteModal.game && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white p-6 rounded-lg max-w-md w-full mx-4">
            <h3 className="text-lg font-semibold mb-4">Delete Game?</h3>
            <p className="text-gray-600 mb-6">
              Are you sure you want to delete &ldquo;{getGameLabel(deleteModal.game)}&rdquo;? 
              This action cannot be undone.
            </p>
            <div className="flex justify-end space-x-3">
              <button
                onClick={() => setDeleteModal({ show: false, game: null })}
                className="px-4 py-2 text-gray-600 border rounded hover:bg-gray-50"
                disabled={deleting}
              >
                Cancel
              </button>
              <button
                onClick={() => handleDeleteGame(deleteModal.game!.id)}
                className="px-4 py-2 bg-red-600 text-white rounded hover:bg-red-700 disabled:opacity-50"
                disabled={deleting}
              >
                {deleting ? 'Deleting...' : 'Delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
})

GameHistory.displayName = 'GameHistory'

export default GameHistory
