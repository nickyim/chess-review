'use client'

import { useEffect, useState } from 'react'
import { useSession } from 'next-auth/react'
import Link from 'next/link';

type Game = {
  id: number
  user_id: number
  pgn: string
  fen: string
  url: string
  created_at: string
}

export default function GameHistory() {
  const { data: session } = useSession()
  const [games, setGames] = useState<Game[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')

  const fetchGames = async () => {
    if (!session?.backendToken) return

    setIsLoading(true)
    setError('')

    try {
      const response = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/games`, {
        headers: {
          'Authorization': `Bearer ${session.backendToken}`,
        },
      })

      if (response.ok) {
        const data = await response.json()
        setGames(data.games || [])
      } else {
        setError('Failed to fetch games')
      }
    } catch (err) {
      setError('Error fetching games')
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    if (session?.backendToken) {
      fetchGames()
    }
  }, [session?.backendToken])

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString()
  }

  const getGameSummary = (game: Game) => {
    if (game.pgn) {
      // Extract opening name from PGN if available
      const lines = game.pgn.split('\n')
      const openingLine = lines.find(line => line.startsWith('[Opening'))
      if (openingLine) {
        const opening = openingLine.match(/"([^"]+)"/)?.[1] || 'Unknown Opening'
        return `Game with ${opening}`
      }
      return 'PGN Game'
    }
    if (game.fen) {
      return 'FEN Position'
    }
    if (game.url) {
      return 'Imported Game'
    }
    return 'Chess Game'
  }

  if (!session?.backendToken) {
    return (
      <section>
        <h2 className="text-xl font-semibold mb-2">Previous Games</h2>
        <div className="bg-yellow-100 text-yellow-800 p-3 rounded">
          ⚠️ Please sign in to view your games
        </div>
      </section>
    )
  }

  return (
    <section>
      <div className="flex justify-between items-center mb-4">
        <h2 className="text-xl font-semibold">Previous Games</h2>
        <button 
          onClick={fetchGames}
          disabled={isLoading}
          className="text-sm bg-gray-200 px-2 py-1 rounded hover:bg-gray-300 disabled:opacity-50"
        >
          {isLoading ? 'Loading...' : 'Refresh'}
        </button>
      </div>

      {error && (
        <div className="bg-red-100 text-red-800 p-3 rounded mb-4">
          ❌ {error}
        </div>
      )}

      {isLoading && games.length === 0 ? (
        <div className="text-center py-8 text-gray-500">
          Loading games...
        </div>
      ) : games.length === 0 ? (
        <div className="text-center py-8 text-gray-500">
          No games uploaded yet. Upload your first game above!
        </div>
      ) : (
        <ul className="space-y-2">
          {games.map((game) => (
            <Link key={game.id} href={`/games/${game.id}`}>
              <li className="border p-3 rounded hover:bg-gray-100 cursor-pointer">
                <p className="font-medium">{getGameSummary(game)}</p>
                <p className="text-sm text-gray-500">{formatDate(game.created_at)}</p>
                {game.url && (
                  <a 
                    href={game.url} 
                    target="_blank" 
                    rel="noopener noreferrer"
                    className="text-sm text-blue-600 hover:underline"
                    onClick={(e) => e.stopPropagation()} // so it doesn't trigger the Link
                  >
                    View Original Game
                  </a>
                )}
              </li>
            </Link>
          ))}
        </ul>
      )}
    </section>
  )
}
