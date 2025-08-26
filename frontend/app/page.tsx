'use client'

import { useSelector } from 'react-redux'
import { useRef, useState } from 'react'
import { selectUser, selectIsAuthenticated } from '@/lib/slices/authSlice'
import GameHistory from "@/components/GameHistory"
import GameInput from "@/components/GameInput"

export default function HomePage() {
  const user = useSelector(selectUser)
  const isAuthenticated = useSelector(selectIsAuthenticated)
  const gameHistoryRef = useRef<{ refreshGames: () => void } | null>(null)
  const [isAnalyzing, setIsAnalyzing] = useState(false)

  const handleGameSubmitted = () => {
    // Refresh game history when a new game is submitted
    if (gameHistoryRef.current?.refreshGames) {
      gameHistoryRef.current.refreshGames()
    }
  }

  const handleProgressUpdate = () => {
    // Refresh game history on progress updates (when analysis completes)
    if (gameHistoryRef.current?.refreshGames) {
      gameHistoryRef.current.refreshGames()
    }
  }

  const handleSubmittingStateChange = (isSubmitting: boolean) => {
    setIsAnalyzing(isSubmitting)
  }

  // Simple loading state while auth resolves
  if (!isAuthenticated || !user) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-white">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mx-auto"></div>
          <p className="mt-4 text-gray-600">Loading...</p>
        </div>
      </div>
    )
  }

  return (
    <div>
      <main className="p-6 max-w-4xl mx-auto">
        <GameInput 
          onGameSubmitted={handleGameSubmitted}
          onProgressUpdate={handleProgressUpdate}
          onSubmittingStateChange={handleSubmittingStateChange}
        />
        <hr className="my-8" />
        <GameHistory ref={gameHistoryRef} isAnalyzing={isAnalyzing} />
      </main>
    </div>
  )
}
