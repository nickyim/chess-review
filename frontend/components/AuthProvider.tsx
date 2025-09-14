'use client'

import React, { createContext, useContext, useEffect, useRef, useState, useCallback, Suspense } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { useRouter, useSearchParams } from 'next/navigation'
import {
  selectAuth,
  selectIsAuthenticated,
  selectIsRefreshing,
  selectAuthError,
  selectIsIdleWarningShown,
  updateLastActivity,
  showIdleWarning,
  extendIdleTimeout,
  clearError,
  refreshToken,
  logout,
  getUserProfile,
  setAccessToken,
} from '@/lib/slices/authSlice'
import { AppDispatch } from '@/lib/store'

const IDLE_TIMEOUT_MINUTES = parseInt(process.env.NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES || '15')
const IDLE_WARNING_SECONDS = parseInt(process.env.NEXT_PUBLIC_IDLE_WARNING_SECONDS || '90')

// Component to handle URL search params
const AuthCallbackHandler: React.FC<{ onTokenFound: (token: string) => void }> = ({ onTokenFound }) => {
  const searchParams = useSearchParams()
  
  useEffect(() => {
    const urlToken = searchParams.get('access_token')
    if (urlToken) {
      onTokenFound(urlToken)
    }
  }, [searchParams, onTokenFound])

  return null
}

interface AuthContextType {
  isAuthenticated: boolean
  isRefreshing: boolean
  error: string | null
  clearError: () => void
  logout: (logoutAll?: boolean) => void
  extendIdleTimeout: () => void
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export const useAuth = () => {
  const context = useContext(AuthContext)
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}

interface AuthProviderProps {
  children: React.ReactNode
}

export const AuthProvider: React.FC<AuthProviderProps> = ({ children }) => {
  const dispatch = useDispatch<AppDispatch>()
  const router = useRouter()
  
  const auth = useSelector(selectAuth)
  const isAuthenticated = useSelector(selectIsAuthenticated)
  const isRefreshing = useSelector(selectIsRefreshing)
  const error = useSelector(selectAuthError)
  const isIdleWarningShown = useSelector(selectIsIdleWarningShown)

  const [initialized, setInitialized] = useState(false)

  // Handle OAuth callback token
  const handleTokenFound = useCallback((token: string) => {
    console.log('AuthProvider: Found access token in URL, processing...')
    dispatch(setAccessToken(token))
    try { localStorage.setItem('access_token', token) } catch {}
    dispatch(getUserProfile())
    
    // Clean URL without causing navigation
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href)
      url.searchParams.delete('access_token')
      window.history.replaceState(null, '', url.pathname + url.search)
    }
  }, [dispatch])

  // --- 1. Initialize: Handle localStorage token ---
  useEffect(() => {
    if (initialized) return

    // Try to hydrate from localStorage
    try {
      const stored = localStorage.getItem('access_token')
      if (stored && !auth.accessToken && auth.status === 'anonymous') {
        console.log('AuthProvider: Found stored access token, verifying...')
        dispatch(setAccessToken(stored))
        dispatch(getUserProfile())
      }
    } catch {}
    
    setInitialized(true)
  }, [initialized, dispatch, auth.accessToken, auth.status])

  // --- 2. Simple redirect logic ---
  useEffect(() => {
    if (!initialized) return

    const currentPath = window.location.pathname
    const isAuthPage = currentPath.startsWith('/auth')

    // Redirect unauthenticated users to auth page
    if (!isAuthenticated && !isRefreshing && auth.status === 'anonymous') {
      if (!isAuthPage) {
        const returnTo = encodeURIComponent(currentPath + window.location.search)
        console.log('AuthProvider: Redirecting unauthenticated user to auth')
        router.replace(`/auth?next=${returnTo}`)
        return
      }
    }

    // Redirect authenticated users away from auth page
    if (isAuthenticated && auth.status === 'authenticated' && isAuthPage) {
      // Check URL for next parameter
      const urlParams = new URLSearchParams(window.location.search)
      const next = urlParams.get('next')
      const targetPath = next ? decodeURIComponent(next) : '/'
      console.log('AuthProvider: Redirecting authenticated user to:', targetPath)
      router.replace(targetPath)
    }
  }, [initialized, isAuthenticated, isRefreshing, auth.status, router])

  // --- 3. Idle timeout and activity monitoring ---
  const idleTimerRef = useRef<NodeJS.Timeout | null>(null)
  const warningTimerRef = useRef<NodeJS.Timeout | null>(null)
  const refreshTimerRef = useRef<NodeJS.Timeout | null>(null)

  const handleUserActivity = useCallback(() => {
    dispatch(updateLastActivity())
    
    // Reset idle warning if it's currently shown
    if (isIdleWarningShown) {
      dispatch(extendIdleTimeout())
      if (warningTimerRef.current) {
        clearTimeout(warningTimerRef.current)
        warningTimerRef.current = null
      }
    }
  }, [dispatch, isIdleWarningShown])

  useEffect(() => {
    if (isAuthenticated) {
      const events = ['mousedown', 'mousemove', 'keypress', 'scroll', 'touchstart', 'click']
      events.forEach(event => {
        document.addEventListener(event, handleUserActivity, true)
      })
      return () => {
        events.forEach(event => {
          document.removeEventListener(event, handleUserActivity, true)
        })
      }
    }
  }, [isAuthenticated, handleUserActivity])

  const handleIdleTimeout = useCallback(() => {
    if (isAuthenticated && !isIdleWarningShown) {
      dispatch(showIdleWarning())
      warningTimerRef.current = setTimeout(() => {
        dispatch(logout(false))
        router.push('/auth?timeout=1')
      }, IDLE_WARNING_SECONDS * 1000)
    }
  }, [isAuthenticated, isIdleWarningShown, dispatch, router])

  useEffect(() => {
    if (isAuthenticated) {
      if (idleTimerRef.current) clearTimeout(idleTimerRef.current)
      idleTimerRef.current = setTimeout(handleIdleTimeout, IDLE_TIMEOUT_MINUTES * 60 * 1000)
      return () => {
        if (idleTimerRef.current) clearTimeout(idleTimerRef.current)
      }
    }
  }, [isAuthenticated, auth.lastActivity, handleIdleTimeout])

  const handleProactiveRefresh = useCallback(() => {
    if (isAuthenticated && auth.accessTokenMeta) {
      const now = Date.now()
      const timeSinceLastActivity = now - auth.lastActivity
      const maxIdleBeforeRefresh = (IDLE_TIMEOUT_MINUTES - 2) * 60 * 1000 // Stop refreshing 2 minutes before idle timeout
      
      // Only refresh if:
      // 1. It's time to refresh the token
      // 2. No refresh attempts in progress
      // 3. User has been active recently (not idle for too long)
      if (
        now >= auth.accessTokenMeta.willRefreshAt && 
        auth.refreshAttempts === 0 &&
        timeSinceLastActivity < maxIdleBeforeRefresh
      ) {
        console.log('AuthProvider: Proactively refreshing token due to upcoming expiry')
        dispatch(refreshToken())
      } else if (timeSinceLastActivity >= maxIdleBeforeRefresh) {
        console.log('AuthProvider: Skipping token refresh due to user inactivity')
      }
    }
  }, [isAuthenticated, auth.accessTokenMeta, auth.refreshAttempts, auth.lastActivity, dispatch])

  useEffect(() => {
    if (isAuthenticated && auth.accessTokenMeta) {
      if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current)
      const now = Date.now()
      const timeUntilRefresh = Math.max(0, auth.accessTokenMeta.willRefreshAt - now)
      
      if (timeUntilRefresh > 0) {
        refreshTimerRef.current = setTimeout(handleProactiveRefresh, timeUntilRefresh)
      } else {
        // Check if we should refresh immediately
        handleProactiveRefresh()
      }
      
      return () => {
        if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current)
      }
    }
  }, [isAuthenticated, auth.accessTokenMeta, auth.lastActivity, handleProactiveRefresh]) // Added auth.lastActivity dependency

  // --- 4. Idle warning extension ---
  function handleExtendIdleTimeout() {
    dispatch(extendIdleTimeout())
    if (warningTimerRef.current) {
      clearTimeout(warningTimerRef.current)
      warningTimerRef.current = null
    }
  }

  // --- 5. Context functions ---
  function handleLogout(logoutAll: boolean = false) {
    dispatch(logout(logoutAll))
  }

  function handleClearError() {
    dispatch(clearError())
  }

  // --- 6. Cleanup ---
  useEffect(() => {
    return () => {
      if (idleTimerRef.current) clearTimeout(idleTimerRef.current)
      if (warningTimerRef.current) clearTimeout(warningTimerRef.current)
      if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current)
    }
  }, [])

  const contextValue: AuthContextType = {
    isAuthenticated,
    isRefreshing,
    error,
    clearError: handleClearError,
    logout: handleLogout,
    extendIdleTimeout: handleExtendIdleTimeout,
  }

  return (
    <AuthContext.Provider value={contextValue}>
      {/* Handle OAuth callback tokens */}
      <Suspense fallback={null}>
        <AuthCallbackHandler onTokenFound={handleTokenFound} />
      </Suspense>
      {children}
      {/* Idle Warning Modal */}
      {isIdleWarningShown && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white p-6 rounded-lg shadow-lg max-w-md w-full mx-4">
            <h3 className="text-lg font-semibold mb-4">Session Timeout Warning</h3>
            <p className="text-gray-600 mb-6">
              You&apos;ve been inactive for a while. Your session will expire in{' '}
              {Math.ceil((auth.idleWarningExpiresAt! - Date.now()) / 1000)} seconds.
            </p>
            <div className="flex space-x-3">
              <button
                onClick={handleExtendIdleTimeout}
                className="flex-1 bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700"
              >
                Stay Signed In
              </button>
              <button
                onClick={() => handleLogout()}
                className="flex-1 bg-gray-300 text-gray-700 px-4 py-2 rounded hover:bg-gray-400"
              >
                Sign Out
              </button>
            </div>
          </div>
        </div>
      )}
    </AuthContext.Provider>
  )
}
