import { createSlice, createAsyncThunk, PayloadAction } from '@reduxjs/toolkit'
import { jwtDecode } from 'jwt-decode'

// Types
export interface User {
  id: number
  email: string
  name: string
  roles: string[]
  tenant_id?: string
}

export interface AccessTokenMeta {
  exp: number
  willRefreshAt: number
}

export interface AuthState {
  status: 'anonymous' | 'authenticated' | 'refreshing'
  user: User | null
  accessTokenMeta: AccessTokenMeta | null
  accessToken: string | null
  isIdleWarningShown: boolean
  idleWarningExpiresAt: number | null
  lastActivity: number
  refreshAttempts: number
  error: string | null
}

// Constants
const IDLE_WARNING_SECONDS = parseInt(process.env.NEXT_PUBLIC_IDLE_WARNING_SECONDS || '90')
const REFRESH_PROACTIVE_SECONDS = parseInt(process.env.NEXT_PUBLIC_REFRESH_PROACTIVE_SECONDS || '60')

// BroadcastChannel for multi-tab sync - simplified
let authChannel: BroadcastChannel | null = null
if (typeof window !== 'undefined') {
  authChannel = new BroadcastChannel('auth')
}

// Utility functions
interface JWTPayload {
  exp: number
  [key: string]: string | number | boolean | null | undefined
}

const getTokenExpiry = (token: string): number => {
  try {
    const decoded = jwtDecode<JWTPayload>(token)
    return decoded.exp * 1000 // ms
  } catch {
    return 0
  }
}

// API functions
const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000'

const apiRequest = async (endpoint: string, options: RequestInit = {}) => {
  const apiPath = endpoint.startsWith('/api') ? endpoint : `/api${endpoint}`
  const response = await fetch(`${API_BASE}${apiPath}`, {
    ...options,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...options.headers,
    },
  })
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Request failed' }))
    throw new Error(error.detail || 'Request failed')
  }
  return response.json()
}

// Async thunks
export const login = createAsyncThunk(
  'auth/login',
  async (credentials: { email: string; password?: string; rememberMe?: boolean }) => {
    const response = await apiRequest('/auth/login', {
      method: 'POST',
      body: JSON.stringify(credentials),
    })
    return response
  }
)

export const register = createAsyncThunk(
  'auth/register',
  async (userData: { email: string; name: string; password?: string }) => {
    const response = await apiRequest('/auth/register', {
      method: 'POST',
      body: JSON.stringify(userData),
    })
    return response
  }
)

export const refreshToken = createAsyncThunk(
  'auth/refreshToken',
  async (_, { rejectWithValue }) => {
    try {
      // Send empty body since refresh token is in HTTP-only cookie
      const response = await apiRequest('/auth/refresh', { 
        method: 'POST',
        body: JSON.stringify({})  // Send empty object to satisfy Pydantic validation
      })
      return response
    } catch (error) {
      return rejectWithValue(error instanceof Error ? error.message : 'Refresh failed')
    }
  }
)

export const logout = createAsyncThunk(
  'auth/logout',
  async (logoutAll: boolean = false, { getState }) => {
    const state = getState() as { auth: AuthState }
    const endpoint = logoutAll ? '/auth/logout-all' : '/auth/logout'
    await apiRequest(endpoint, {
      method: 'POST',
      headers: state.auth.accessToken
        ? { 'Authorization': `Bearer ${state.auth.accessToken}` }
        : {},
    })
  }
)

export const getUserProfile = createAsyncThunk(
  'auth/getUserProfile',
  async (_, { getState, rejectWithValue }) => {
    try {
      const state = getState() as { auth: AuthState }
      if (!state.auth.accessToken) {
        throw new Error('No access token')
      }
      const response = await apiRequest('/auth/profile', {
        headers: { 'Authorization': `Bearer ${state.auth.accessToken}` },
      })
      return response
    } catch (error) {
      return rejectWithValue(error instanceof Error ? error.message : 'Failed to get profile')
    }
  }
)

// Initial state
const initialState: AuthState = {
  status: 'anonymous',
  user: null,
  accessTokenMeta: null,
  accessToken: null,
  isIdleWarningShown: false,
  idleWarningExpiresAt: null,
  lastActivity: Date.now(),
  refreshAttempts: 0,
  error: null,
}

// Slice
const authSlice = createSlice({
  name: 'auth',
  initialState,
  reducers: {
    setAccessToken: (state, action: PayloadAction<string>) => {
      const token = action.payload
      state.accessToken = token
      if (token) {
        const exp = getTokenExpiry(token)
        state.accessTokenMeta = {
          exp,
          willRefreshAt: exp - (REFRESH_PROACTIVE_SECONDS * 1000),
        }
      } else {
        state.accessTokenMeta = null
      }
    },
    updateLastActivity: (state) => {
      state.lastActivity = Date.now()
      state.isIdleWarningShown = false
      state.idleWarningExpiresAt = null
    },
    showIdleWarning: (state) => {
      state.isIdleWarningShown = true
      state.idleWarningExpiresAt = Date.now() + (IDLE_WARNING_SECONDS * 1000)
    },
    hideIdleWarning: (state) => {
      state.isIdleWarningShown = false
      state.idleWarningExpiresAt = null
    },
    extendIdleTimeout: (state) => {
      state.lastActivity = Date.now()
      state.isIdleWarningShown = false
      state.idleWarningExpiresAt = null
    },
    clearError: (state) => {
      state.error = null
    },
    resetRefreshAttempts: (state) => {
      state.refreshAttempts = 0
    },
    // Multi-tab sync
    syncLogin: (state, action: PayloadAction<{ user: User; accessToken: string }>) => {
      state.status = 'authenticated'
      state.user = action.payload.user
      state.accessToken = action.payload.accessToken
      state.refreshAttempts = 0
      state.error = null
      const exp = getTokenExpiry(action.payload.accessToken)
      state.accessTokenMeta = { exp, willRefreshAt: exp - (REFRESH_PROACTIVE_SECONDS * 1000) }
    },
    syncLogout: (state) => {
      state.status = 'anonymous'
      state.user = null
      state.accessToken = null
      state.accessTokenMeta = null
      state.isIdleWarningShown = false
      state.idleWarningExpiresAt = null
      state.refreshAttempts = 0
      state.error = null
    },
    syncIdleWarning: (state) => {
      state.isIdleWarningShown = true
      state.idleWarningExpiresAt = Date.now() + (IDLE_WARNING_SECONDS * 1000)
    },
    syncIdleExtended: (state) => {
      state.lastActivity = Date.now()
      state.isIdleWarningShown = false
      state.idleWarningExpiresAt = null
    },
  },
  extraReducers: (builder) => {
    // Login
    builder
      .addCase(login.pending, (state) => {
        state.status = 'refreshing'
        state.error = null
      })
      .addCase(login.fulfilled, (state, action) => {
        state.status = 'authenticated'
        state.user = action.payload.user
        state.accessToken = action.payload.access_token
        state.refreshAttempts = 0
        state.error = null
        const exp = getTokenExpiry(action.payload.access_token)
        state.accessTokenMeta = { exp, willRefreshAt: exp - (REFRESH_PROACTIVE_SECONDS * 1000) }
        authChannel?.postMessage({
          type: 'LOGIN_SUCCESS',
          payload: { user: action.payload.user, accessToken: action.payload.access_token },
        })
      })
      .addCase(login.rejected, (state, action) => {
        state.status = 'anonymous'
        state.error = action.error.message || 'Login failed'
      })

    // Register
    builder
      .addCase(register.pending, (state) => {
        state.status = 'refreshing'
        state.error = null
      })
      .addCase(register.fulfilled, (state, action) => {
        state.status = 'authenticated'
        state.user = action.payload.user
        state.accessToken = action.payload.access_token
        state.refreshAttempts = 0
        state.error = null
        const exp = getTokenExpiry(action.payload.access_token)
        state.accessTokenMeta = { exp, willRefreshAt: exp - (REFRESH_PROACTIVE_SECONDS * 1000) }
        authChannel?.postMessage({
          type: 'LOGIN_SUCCESS',
          payload: { user: action.payload.user, accessToken: action.payload.access_token },
        })
      })
      .addCase(register.rejected, (state, action) => {
        state.status = 'anonymous'
        state.error = action.error.message || 'Registration failed'
      })

    // Refresh token
    builder
      .addCase(refreshToken.pending, (state) => {
        state.status = 'refreshing'
        state.refreshAttempts += 1
      })
      .addCase(refreshToken.fulfilled, (state, action) => {
        state.status = 'authenticated'
        state.user = action.payload.user
        state.accessToken = action.payload.access_token
        state.refreshAttempts = 0
        state.error = null
        const exp = getTokenExpiry(action.payload.access_token)
        state.accessTokenMeta = { exp, willRefreshAt: exp - (REFRESH_PROACTIVE_SECONDS * 1000) }
        authChannel?.postMessage({
          type: 'REFRESH_SUCCESS',
          payload: { user: action.payload.user, accessToken: action.payload.access_token },
        })
      })
      .addCase(refreshToken.rejected, (state, action) => {
        state.status = 'anonymous'
        state.user = null
        state.accessToken = null
        state.accessTokenMeta = null
        state.error = (action.payload as string) || 'Token refresh failed'
        try { localStorage.removeItem('access_token') } catch {}
        authChannel?.postMessage({ type: 'LOGOUT' })
      })

    // Get user profile (don't change status to refreshing if we already have a token)
    builder
      .addCase(getUserProfile.pending, (state) => {
        // Only set to refreshing if we don't have a user yet
        if (!state.user) {
          state.status = 'refreshing'
        }
      })
      .addCase(getUserProfile.fulfilled, (state, action) => {
        state.user = action.payload
        state.status = 'authenticated'
      })
      .addCase(getUserProfile.rejected, (state, action) => {
        state.status = 'anonymous'
        state.user = null
        state.error = (action.payload as string) || 'Failed to get profile'
        state.accessToken = null
        state.accessTokenMeta = null
        try { localStorage.removeItem('access_token') } catch {}
        authChannel?.postMessage({ type: 'LOGOUT' })
      })

    // Logout
    builder.addCase(logout.fulfilled, (state) => {
      state.status = 'anonymous'
      state.user = null
      state.accessToken = null
      state.accessTokenMeta = null
      state.isIdleWarningShown = false
      state.idleWarningExpiresAt = null
      state.refreshAttempts = 0
      state.error = null
      try { localStorage.removeItem('access_token') } catch {}
      authChannel?.postMessage({ type: 'LOGOUT' })
    })
  },
})

// Actions
export const {
  setAccessToken,
  updateLastActivity,
  showIdleWarning,
  hideIdleWarning,
  extendIdleTimeout,
  clearError,
  resetRefreshAttempts,
  syncLogin,
  syncLogout,
  syncIdleWarning,
  syncIdleExtended,
} = authSlice.actions

// Selectors
export const selectAuth = (state: { auth: AuthState }) => state.auth
export const selectUser = (state: { auth: AuthState }) => state.auth.user
export const selectAccessToken = (state: { auth: AuthState }) => state.auth.accessToken
export const selectIsAuthenticated = (state: { auth: AuthState }): boolean => {
  const auth = state.auth
  return Boolean(
    (auth.status === 'authenticated' || (auth.status === 'refreshing' && auth.user)) && 
    auth.accessToken && 
    auth.user
  )
}
export const selectIsRefreshing = (state: { auth: AuthState }): boolean => state.auth.status === 'refreshing'
export const selectAuthError = (state: { auth: AuthState }) => state.auth.error
export const selectIsIdleWarningShown = (state: { auth: AuthState }) => state.auth.isIdleWarningShown

export default authSlice.reducer

// Passive channel listener (no-op handlers here on purpose)
if (typeof window !== 'undefined' && authChannel) {
  authChannel.onmessage = () => {}
}
