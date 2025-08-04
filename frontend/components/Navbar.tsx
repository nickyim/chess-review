'use client'

import { useSession, signIn, signOut } from 'next-auth/react'

export default function Navbar() {
  const { data: session } = useSession()

  return (
    <nav className="flex justify-between items-center p-4 border-b bg-white">
      <span className="text-lg font-semibold">Chess Review</span>
      {session ? (
        <div className="flex items-center gap-3">
          <p className="text-sm text-gray-600">{session.user?.email}</p>
          <button
            onClick={() => signOut()}
            className="px-3 py-1 text-sm bg-gray-200 rounded hover:bg-gray-300"
          >
            Logout
          </button>
        </div>
      ) : (
        <button
          onClick={() => signIn('google')}
          className="px-3 py-1 text-sm bg-blue-600 text-white rounded hover:bg-blue-700"
        >
          Login
        </button>
      )}
    </nav>
  )
}
