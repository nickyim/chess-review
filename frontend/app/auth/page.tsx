'use client'

import React, { useState, useEffect, Suspense } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { useSearchParams } from 'next/navigation'
import {
  selectAuthError,
  selectIsRefreshing,
  clearError,
  selectIsAuthenticated,
} from '@/lib/slices/authSlice'
import { AppDispatch } from '@/lib/store'

// Error codes the backend's OAuth callback redirects back with (?error=...)
const OAUTH_ERROR_MESSAGES: Record<string, string> = {
  oauth_cancelled: 'Sign-in was cancelled.',
  oauth_state: 'Your sign-in link expired or was invalid. Please try again.',
  oauth_failed: 'Google sign-in failed. Please try again.',
  email_unverified: 'Your Google account email is not verified.',
  account_exists: 'An account with this email already exists under a different sign-in method.',
  account_disabled: 'This account has been disabled.',
}

function AuthPageContent() {
  const dispatch = useDispatch<AppDispatch>()
  const searchParams = useSearchParams()

  const error = useSelector(selectAuthError)
  const isRefreshing = useSelector(selectIsRefreshing)
  const isAuthenticated = useSelector(selectIsAuthenticated)

  const [isRedirecting, setIsRedirecting] = useState(false)
  const [oauthError, setOauthError] = useState<string | null>(null)

  // Query parameters for banners
  const signedOut = searchParams.get('signedOut')
  const reauth = searchParams.get('reauth')
  const timeout = searchParams.get('timeout')
  const accessToken = searchParams.get('access_token')
  const loginError = searchParams.get('error')
  const loginErrorMessage = loginError ? (OAUTH_ERROR_MESSAGES[loginError] ?? OAUTH_ERROR_MESSAGES.oauth_failed) : null

  useEffect(() => {
    dispatch(clearError())
  }, [dispatch])

  // Show loading spinner if processing OAuth callback or authenticated
  if (accessToken || (isAuthenticated && !error)) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-white">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-green-600 mx-auto"></div>
          <p className="mt-4 text-gray-600">
            {accessToken ? 'Processing login...' : 'Redirecting...'}
          </p>
        </div>
      </div>
    )
  }

  const handleOAuthLogin = () => {
    const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8000'
    
    // Check if backend is reachable first
    setIsRedirecting(true)
    setOauthError(null)
    // Give up after 5 s: a hung backend accepts the connection but never answers,
    // which would otherwise leave the button stuck on "Redirecting..." forever.
    fetch(`${apiBase}/health`, { method: 'GET', signal: AbortSignal.timeout(5000) })
      .then((response) => {
        if (!response.ok) throw new Error(`Health check failed: ${response.status}`)
        window.location.href = `${apiBase}/api/auth/google`
      })
      .catch((err) => {
        setIsRedirecting(false)
        setOauthError(
          err instanceof DOMException && err.name === 'TimeoutError'
            ? 'The server is not responding. Please try again in a moment.'
            : 'Backend server is not running. Please start the backend server first.'
        )
      })
  }

  return (
    <div className="min-h-screen bg-gray-50 flex flex-col justify-center py-12 sm:px-6 lg:px-8">
      <div className="sm:mx-auto sm:w-full sm:max-w-md">
        <h2 className="mt-6 text-center text-3xl font-extrabold text-gray-900">
          Sign in to Chess Review
        </h2>
        <p className="mt-2 text-center text-sm text-gray-600">
          New here? Signing in with Google creates your account.
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        <div className="bg-white py-8 px-4 shadow sm:rounded-lg sm:px-10">
          {/* Status Messages */}
          {signedOut && (
            <div className="mb-4 bg-green-50 border border-green-200 text-green-700 px-4 py-3 rounded">
              You have been successfully signed out.
            </div>
          )}
          
          {reauth && (
            <div className="mb-4 bg-yellow-50 border border-yellow-200 text-yellow-700 px-4 py-3 rounded">
              Your session has expired. Please sign in again.
            </div>
          )}
          
          {timeout && (
            <div className="mb-4 bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded">
              You were signed out due to inactivity. Please sign in again.
            </div>
          )}

          {/* Error Message */}
          {error && (
            <div className="mb-4 bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded">
              {error}
            </div>
          )}

          {/* OAuth Error */}
          {(oauthError || loginErrorMessage) && (
            <div className="mb-4 bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded">
              {oauthError || loginErrorMessage}
            </div>
          )}

          <div>
            <div>
              <button
                onClick={handleOAuthLogin}
                disabled={isRedirecting || isRefreshing}
                className="w-full inline-flex justify-center py-2 px-4 border border-gray-300 rounded-md shadow-sm bg-white text-sm font-medium text-gray-500 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <svg className="w-5 h-5" viewBox="0 0 24 24">
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/>
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
                  <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/>
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
                </svg>
                <span className="ml-2">{isRedirecting ? 'Redirecting to Google...' : 'Continue with Google'}</span>
              </button>
            </div>
          </div>

          <div className="mt-6 text-center">
            <p className="text-xs text-gray-500">
              By signing in, you agree to our{' '}
              <a href="#" className="text-blue-600 hover:text-blue-500">
                Terms of Service
              </a>{' '}
              and{' '}
              <a href="#" className="text-blue-600 hover:text-blue-500">
                Privacy Policy
              </a>
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}

export default function AuthPage() {
  return (
    <Suspense fallback={
      <div className="flex items-center justify-center min-h-screen bg-white">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mx-auto"></div>
          <p className="mt-4 text-gray-600">Loading...</p>
        </div>
      </div>
    }>
      <AuthPageContent />
    </Suspense>
  )
}
