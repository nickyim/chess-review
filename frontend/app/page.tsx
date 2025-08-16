'use client'

import { useSelector } from 'react-redux'
import { selectUser, selectIsAuthenticated } from '@/lib/slices/authSlice'
import GameHistory from "@/components/GameHistory"
import GameInput from "@/components/GameInput"

export default function HomePage() {
  const user = useSelector(selectUser)
  const isAuthenticated = useSelector(selectIsAuthenticated)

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
      <h1>Welcome, {user.name}</h1>
      <main className="p-6 max-w-4xl mx-auto">
        <h1 className="text-3xl font-bold mb-6">Chess Game Review</h1>
        <GameInput />
        <hr className="my-8" />
        <GameHistory />
      </main>
    </div>
  )
}
