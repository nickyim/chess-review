'use client'

import { useSelector, useDispatch } from 'react-redux'
import { useRouter } from 'next/navigation'
import { selectUser, selectIsAuthenticated, logout } from '@/lib/slices/authSlice'
import { AppDispatch } from '@/lib/store'

export default function Navbar() {
  const dispatch = useDispatch<AppDispatch>()
  const router = useRouter()
  const user = useSelector(selectUser)
  const isAuthenticated = useSelector(selectIsAuthenticated)

  const handleLogout = async () => {
    try {
      await dispatch(logout(false))
      router.push('/auth?signedOut=1')
    } catch (error) {
      console.error('Logout failed:', error)
      // Still redirect even if logout fails
      router.push('/auth?signedOut=1')
    }
  }

  const handleGoHome = () => {
    router.push('/')
  }

  const handleLogin = () => {
    router.push('/auth')
  }

  return (
    <nav className="flex justify-between items-center p-4 border-b bg-white">
      <button
        onClick={handleGoHome}
        className="text-lg font-semibold text-black hover:text-gray-600 transition-colors cursor-pointer"
      >
        Chess Review
      </button>
      {isAuthenticated && user ? (
        <div className="flex items-center gap-3">
          <p className="text-sm text-gray-600">{user.email}</p>
          <button
            onClick={handleLogout}
            className="px-3 py-1 text-sm bg-gray-200 rounded text-gray-600 hover:bg-gray-300"
          >
            Logout
          </button>
        </div>
      ) : (
        <button
          onClick={handleLogin}
          className="px-3 py-1 text-sm bg-blue-600 text-white rounded hover:bg-blue-700"
        >
          Login
        </button>
      )}
    </nav>
  )
}
