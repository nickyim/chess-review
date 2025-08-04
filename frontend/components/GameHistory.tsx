'use client'

import { useEffect, useState } from 'react'

type Game = {
  id: string
  date: string
  summary: string
}

export default function GameHistory() {
  const [games, setGames] = useState<Game[]>([])

  useEffect(() => {
    // TODO: fetch from backend
    setGames([
      { id: '1', date: '2025-08-02', summary: 'Win vs 1471 (Caro-Kann)' },
    ])
  }, [])

  return (
    <section>
      <h2 className="text-xl font-semibold mb-2">Previous Games</h2>
      <ul className="space-y-2">
        {games.map((game) => (
          <li
            key={game.id}
            className="border p-3 rounded hover:bg-gray-100 cursor-pointer"
          >
            <p className="font-medium">{game.summary}</p>
            <p className="text-sm text-gray-500">{game.date}</p>
          </li>
        ))}
      </ul>
    </section>
  )
}
