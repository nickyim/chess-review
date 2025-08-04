'use client'

import { useState } from 'react'

export default function GameInput() {
  const [pgn, setPgn] = useState('')
  const [fen, setFen] = useState('')
  const [url, setUrl] = useState('')

  return (
    <section className="space-y-4">
      <textarea
        placeholder="Paste PGN here..."
        className="w-full h-32 border p-3 rounded"
        value={pgn}
        onChange={(e) => setPgn(e.target.value)}
      />

      <input
        type="text"
        placeholder="Or enter FEN..."
        className="w-full border p-3 rounded"
        value={fen}
        onChange={(e) => setFen(e.target.value)}
      />

      <input
        type="text"
        placeholder="Or import from Chess.com game URL..."
        className="w-full border p-3 rounded"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
      />

      <button className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700">
        Analyze
      </button>
    </section>
  )
}
