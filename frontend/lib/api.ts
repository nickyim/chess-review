import { store } from './store'
import { refreshToken, logout } from './slices/authSlice'
import { selectAccessToken } from './slices/authSlice'

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000'

interface ApiRequestOptions extends RequestInit {
  skipAuth?: boolean
  skipRefresh?: boolean
}

class ApiClient {
  private refreshPromise: Promise<any> | null = null

  private async makeRequest(endpoint: string, options: ApiRequestOptions = {}): Promise<Response> {
    const { skipAuth = false, skipRefresh = false, ...requestOptions } = options
    
    // Get current access token
    const state = store.getState()
    const accessToken = selectAccessToken(state)
    
    // Prepare headers
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(requestOptions.headers as Record<string, string> || {}),
    }
    
    // Add authorization header if we have a token and auth is not skipped
    if (accessToken && !skipAuth) {
      headers.Authorization = `Bearer ${accessToken}`
    }
    
    // Make the request
    const response = await fetch(`${API_BASE}/api${endpoint}`, {
      ...requestOptions,
      headers,
      credentials: 'include',
    })
    
    return response
  }

  private async handleResponse(response: Response, endpoint: string, options: ApiRequestOptions = {}): Promise<any> {
    const { skipAuth = false, skipRefresh = false } = options
    
    // If response is ok, return the data
    if (response.ok) {
      const contentType = response.headers.get('content-type')
      if (contentType && contentType.includes('application/json')) {
        return response.json()
      }
      return response.text()
    }
    
    // Handle 401 Unauthorized
    if (response.status === 401 && !skipAuth && !skipRefresh) {
      return this.handleUnauthorized(endpoint, options)
    }
    
    // Handle other errors
    const errorData = await response.json().catch(() => ({ detail: 'Request failed' }))
    throw new ApiError(response.status, errorData.detail || 'Request failed')
  }

  private async handleUnauthorized(endpoint: string, options: ApiRequestOptions): Promise<any> {
    // If we're already trying to refresh, wait for that to complete
    if (this.refreshPromise) {
      await this.refreshPromise
      // Retry the original request
      return this.request(endpoint, { ...options, skipRefresh: true })
    }
    
    // Start a new refresh attempt
    this.refreshPromise = this.performRefresh()
    
    try {
      await this.refreshPromise
      // Retry the original request
      return this.request(endpoint, { ...options, skipRefresh: true })
    } catch (error) {
      // Refresh failed, logout user
      store.dispatch(logout(false))
      throw new ApiError(401, 'Session expired - please sign in again')
    } finally {
      this.refreshPromise = null
    }
  }

  private async performRefresh(): Promise<void> {
    try {
      await store.dispatch(refreshToken()).unwrap()
    } catch (error) {
      // Refresh failed, logout user
      store.dispatch(logout(false))
      throw error
    }
  }

  async request(endpoint: string, options: ApiRequestOptions = {}): Promise<any> {
    const response = await this.makeRequest(endpoint, options)
    return this.handleResponse(response, endpoint, options)
  }

  // Convenience methods
  async get(endpoint: string, options: ApiRequestOptions = {}): Promise<any> {
    return this.request(endpoint, { ...options, method: 'GET' })
  }

  async post(endpoint: string, data?: any, options: ApiRequestOptions = {}): Promise<any> {
    return this.request(endpoint, {
      ...options,
      method: 'POST',
      body: data ? JSON.stringify(data) : undefined,
    })
  }

  async put(endpoint: string, data?: any, options: ApiRequestOptions = {}): Promise<any> {
    return this.request(endpoint, {
      ...options,
      method: 'PUT',
      body: data ? JSON.stringify(data) : undefined,
    })
  }

  async delete(endpoint: string, options: ApiRequestOptions = {}): Promise<any> {
    return this.request(endpoint, { ...options, method: 'DELETE' })
  }

  async patch(endpoint: string, data?: any, options: ApiRequestOptions = {}): Promise<any> {
    return this.request(endpoint, {
      ...options,
      method: 'PATCH',
      body: data ? JSON.stringify(data) : undefined,
    })
  }
}

// Custom error class
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
    this.name = 'ApiError'
  }
}

// Create and export the API client instance
export const api = new ApiClient()

// Export convenience functions for common API calls
export const authApi = {
  login: (credentials: { email: string; password?: string; rememberMe?: boolean }) =>
    api.post('/auth/login', credentials, { skipAuth: true }),
  
  register: (userData: { email: string; name: string; password?: string }) =>
    api.post('/auth/register', userData, { skipAuth: true }),
  
  refresh: () => api.post('/auth/refresh', undefined, { skipAuth: true, skipRefresh: true }),
  
  logout: (logoutAll: boolean = false) => {
    const endpoint = logoutAll ? '/auth/logout-all' : '/auth/logout'
    return api.post(endpoint, undefined, { skipRefresh: true })
  },
  
  getProfile: () => api.get('/auth/profile'),
  
  getSessions: () => api.get('/auth/sessions'),
  
  revokeSession: (sessionId: string) => api.post('/auth/sessions/revoke', { session_id: sessionId }),
}

export const gamesApi = {
  getGames: () => api.get('/games'),
  getGame: (id: string) => api.get(`/games/${id}`),
  createGame: (gameData: any) => api.post('/games', gameData),
  createComprehensiveAnalysis: (gameData: { pgn: string; player_elo?: number }) => api.post('/games/analyze/comprehensive', gameData),
  updateGame: (id: string, gameData: any) => api.put(`/games/${id}`, gameData),
  deleteGame: (id: string) => api.delete(`/games/${id}`),
}
