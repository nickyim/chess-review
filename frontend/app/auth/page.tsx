// app/auth/page.tsx
'use client'

import { signIn } from 'next-auth/react'

export default function AuthPage() {
  return (
    <div className="flex flex-col items-center justify-center h-screen">
      <h1 className="text-2xl mb-4">Welcome to Chess Review</h1>
      <button
        onClick={() => signIn('google', { callbackUrl: '/' })}
        className="bg-blue-600 text-white px-4 py-2 rounded"
      >
        Sign in with Google
      </button>
    </div>
  )
}
