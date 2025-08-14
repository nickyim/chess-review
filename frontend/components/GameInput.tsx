'use client'

import { useState } from 'react'
import { useSession } from 'next-auth/react'

export default function GameInput() {
  const { data: session } = useSession()
  const [pgn, setPgn] = useState('')
  const [fen, setFen] = useState('')
  const [url, setUrl] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [message, setMessage] = useState('')

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    
    if (!session?.backendToken) {
      setMessage('❌ Not authenticated with backend')
      return
    }

    if (!pgn && !fen && !url) {
      setMessage('❌ Please provide PGN, FEN, or URL')
      return
    }

    setIsLoading(true)
    setMessage('')

    try {
      const response = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/games/analyze`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${session.backendToken}`,
        },
        body: JSON.stringify({
          pgn: pgn || '',
          fen: fen || '',
          url: url || '',
        }),
      })

      if (response.ok) {
        const data = await response.json(); // backend should return { id: number, ... }
        setMessage('✅ Game uploaded successfully!');
        setPgn('');
        setFen('');
        setUrl('');
      
        // Redirect to the analysis page for this game
        window.location.href = `/games/${data.id}`;
      }
    } catch (error) {
      setMessage(`❌ Error: ${error}`)
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <section className="space-y-4">
      <form onSubmit={handleSubmit}>
        <textarea
          placeholder="Paste PGN here..."
          className="w-full h-32 border p-3 rounded"
          value={pgn}
          onChange={(e) => setPgn(e.target.value)}
        />

        <input
          type="text"
          placeholder="Or enter FEN..."
          className="w-full border p-3 rounded mt-4"
          value={fen}
          onChange={(e) => setFen(e.target.value)}
        />

        <input
          type="text"
          placeholder="Or import from Chess.com game URL..."
          className="w-full border p-3 rounded mt-4"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />

        <button 
          type="submit"
          disabled={isLoading || !session?.backendToken}
          className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700 disabled:bg-gray-400 mt-4"
        >
          {isLoading ? 'Analyzing...' : 'Analyze Game'}
        </button>
      </form>

      {message && (
        <div className={`p-3 rounded ${message.startsWith('✅') ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'}`}>
          {message}
        </div>
      )}

      {!session?.backendToken && (
        <div className="bg-yellow-100 text-yellow-800 p-3 rounded">
          ⚠️ Please sign in to upload games
        </div>
      )}
    </section>
  )
}
