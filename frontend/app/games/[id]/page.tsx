// app/games/[id]/page.tsx
import GameClient from './GameClient'

async function getGameData(id: string) {
  const API_BASE = process.env.NEXT_PUBLIC_API_URL

  // PUBLIC route fetch — change to /games/{id} if you want private version
  const res = await fetch(`${API_BASE}/api/games/public/${id}`, {
    cache: 'no-store', // always fresh
  })

  if (!res.ok) {
    throw new Error(`Failed to fetch game ${id}`)
  }

  return res.json()
}

export default async function GamePageWrapper({ params }: { params: { id: string } }) {
  const game = await getGameData(params.id)
  return <GameClient game={game} />
}
