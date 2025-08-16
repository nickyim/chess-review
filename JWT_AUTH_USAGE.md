# JWT Auth System Documentation

This document describes the comprehensive JWT authentication system implemented for the Chess Review application.

## Overview

The auth system implements a robust JWT-based authentication with the following features:

- **Short-lived access tokens** (12 minutes) for API authentication
- **Long-lived refresh tokens** (21 days) stored in HTTP-only cookies
- **Token rotation** on every refresh for security
- **Device session management** with ability to revoke individual sessions
- **Idle timeout** (15 minutes) with warning modal
- **Absolute session timeout** (10 hours) enforced by backend
- **Multi-tab synchronization** using BroadcastChannel
- **Automatic token refresh** with retry logic
- **Comprehensive error handling** and user feedback

## Architecture

### Backend (FastAPI)

#### Key Components

1. **Auth Service** (`backend/core/auth.py`)
   - JWT token creation and validation
   - Device session management
   - Refresh token rotation
   - Cookie management

2. **Database Models** (`backend/db/models.py`)
   - `User`: User accounts with roles and tenant support
   - `DeviceSession`: Active device sessions
   - `RefreshTokenFamily`: Token family for rotation

3. **Auth Routes** (`backend/api/routes/auth.py`)
   - Login/Register endpoints
   - Token refresh endpoint
   - Logout endpoints
   - Device session management
   - User profile endpoint

4. **Security Middleware** (`backend/main.py`)
   - CORS configuration
   - Security headers (HSTS, CSP, etc.)
   - Request logging

### Frontend (Next.js)

#### Key Components

1. **Auth Slice** (`frontend/lib/slices/authSlice.ts`)
   - Redux state management for auth
   - Async thunks for API calls
   - Multi-tab synchronization

2. **Auth Provider** (`frontend/components/AuthProvider.tsx`)
   - Authentication state management
   - Idle timeout handling
   - Automatic token refresh
   - Route protection

3. **API Client** (`frontend/lib/api.ts`)
   - Automatic token refresh on 401
   - Retry logic
   - Error handling

4. **Protected Routes** (`frontend/components/ProtectedRoute.tsx`)
   - Route protection component
   - Higher-order component for pages

## Setup Instructions

### Backend Setup

1. **Install Dependencies**
   ```bash
   cd backend
   pip install -r requirements.txt
   ```

2. **Environment Configuration**
   ```bash
   cp env.example .env
   # Edit .env with your configuration
   ```

3. **Database Migration**
   ```bash
   # Create new migration for auth tables
   alembic revision --autogenerate -m "Add auth tables"
   alembic upgrade head
   ```

4. **Generate JWT Keys (Optional)**
   ```bash
   # For production, generate RSA keys
   openssl genrsa -out private.pem 2048
   openssl rsa -in private.pem -pubout -out public.pem
   ```

### Frontend Setup

1. **Install Dependencies**
   ```bash
   cd frontend
   npm install
   ```

2. **Environment Configuration**
   ```bash
   cp env.example .env.local
   # Edit .env.local with your configuration
   ```

## Configuration

### Backend Environment Variables

```env
# Database
DATABASE_URL=postgresql://user:password@localhost/chess_review

# JWT Settings
JWT_ISSUER=chess-review-api
JWT_AUDIENCE=chess-review-client
JWT_ACCESS_TTL_MINUTES=12
JWT_REFRESH_TTL_DAYS=21
JWT_ABSOLUTE_TTL_HOURS=10

# JWT Keys
JWT_SIGNING_KEY=dev-secret-key-change-in-production
# OR for production:
# JWT_PRIVATE_KEY_PEM=-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----
# JWT_PUBLIC_KEY_PEM=-----BEGIN PUBLIC KEY-----\n...\n-----END PUBLIC KEY-----

# Cookie Settings
COOKIE_DOMAIN=
COOKIE_SECURE=false  # true in production
COOKIE_SAMESITE=Lax
COOKIE_HTTPONLY=true

# CORS Settings
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# Security
CSRF_SECRET=dev-csrf-secret-change-in-production
RATE_LIMIT_LOGIN_PER_MIN=5
RATE_LIMIT_REFRESH_PER_MIN=10

# Idle timeout settings
IDLE_TIMEOUT_MINUTES=15
IDLE_WARNING_SECONDS=90

# Environment
ENVIRONMENT=development
LOG_LEVEL=INFO
```

### Frontend Environment Variables

```env
# API Configuration
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_APP_URL=http://localhost:3000

# Auth Settings
NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES=15
NEXT_PUBLIC_IDLE_WARNING_SECONDS=90
NEXT_PUBLIC_REFRESH_PROACTIVE_SECONDS=60

# Environment
NEXT_PUBLIC_ENV=development
```

## Usage Examples

### Backend API Usage

#### Login
```python
POST /api/auth/login
{
  "email": "user@example.com",
  "password": "password",
  "remember_me": true
}

Response:
{
  "access_token": "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...",
  "token_type": "bearer",
  "expires_in": 720,
  "user": {
    "id": 1,
    "email": "user@example.com",
    "name": "John Doe",
    "roles": ["user"],
    "tenant_id": null
  }
}
```

#### Refresh Token
```python
POST /api/auth/refresh
# Refresh token is automatically sent via cookie

Response:
{
  "access_token": "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...",
  "token_type": "bearer",
  "expires_in": 720,
  "user": { ... }
}
```

#### Protected Route
```python
from core.auth import get_current_user

@app.get("/api/protected")
async def protected_route(current_user = Depends(get_current_user)):
    return {"message": f"Hello {current_user.name}"}
```

#### Logout
```python
POST /api/auth/logout
# Clears refresh token cookie and revokes session

POST /api/auth/logout-all
# Revokes all sessions for the user
```

### Frontend Usage

#### Login Component
```tsx
import { useDispatch } from 'react-redux'
import { login } from '@/lib/slices/authSlice'

const LoginForm = () => {
  const dispatch = useDispatch()
  
  const handleLogin = async (credentials) => {
    try {
      await dispatch(login(credentials)).unwrap()
      // Redirect handled by AuthProvider
    } catch (error) {
      // Error handled by slice
    }
  }
}
```

#### Protected Page
```tsx
import { ProtectedRoute } from '@/components/ProtectedRoute'

const DashboardPage = () => {
  return (
    <ProtectedRoute>
      <div>Dashboard content</div>
    </ProtectedRoute>
  )
}

// Or using HOC
export default withAuth(DashboardPage)
```

#### API Calls
```tsx
import { api } from '@/lib/api'

// Automatic token handling
const fetchData = async () => {
  try {
    const data = await api.get('/api/protected-endpoint')
    return data
  } catch (error) {
    // 401 automatically triggers refresh
    // If refresh fails, user is logged out
  }
}
```

#### Auth Hook
```tsx
import { useAuth } from '@/components/AuthProvider'

const MyComponent = () => {
  const { isAuthenticated, logout, extendIdleTimeout } = useAuth()
  
  return (
    <div>
      {isAuthenticated ? (
        <button onClick={() => logout()}>Logout</button>
      ) : (
        <Link href="/auth">Login</Link>
      )}
    </div>
  )
}
```

## Security Features

### Token Security
- Access tokens stored in memory only (never localStorage)
- Refresh tokens in HTTP-only, Secure, SameSite cookies
- Token rotation on every refresh
- Absolute session timeout (10 hours)

### Session Management
- Device-specific sessions
- Ability to revoke individual sessions
- Session activity tracking
- Automatic cleanup of expired sessions

### Security Headers
- HSTS (HTTP Strict Transport Security)
- X-Frame-Options: DENY
- X-Content-Type-Options: nosniff
- Content Security Policy (CSP)

### CORS Configuration
- Strict origin validation
- Credentials support for cookies
- Environment-specific origins

## Testing

### Manual Testing Scenarios

1. **Fresh Login Flow**
   - Login with valid credentials
   - Verify access token and refresh cookie
   - Access protected route

2. **Token Refresh Flow**
   - Wait for access token to expire
   - Make API call, verify automatic refresh
   - Check token rotation

3. **Idle Timeout Flow**
   - Stay idle for 15 minutes
   - Verify warning modal appears
   - Test "Stay Signed In" functionality
   - Test timeout logout

4. **Multi-tab Sync**
   - Open multiple tabs
   - Login in one tab
   - Verify all tabs show authenticated state
   - Logout in one tab
   - Verify all tabs logout

5. **Session Management**
   - Login from multiple devices
   - View active sessions
   - Revoke individual sessions
   - Verify other sessions remain active

### Automated Testing

```bash
# Backend tests
cd backend
pytest tests/

# Frontend tests
cd frontend
npm test
```

## Monitoring and Observability

### Logging
- Structured logging for all auth events
- Request/response logging with timing
- Error logging with context

### Metrics
- Login success/failure rates
- Token refresh success rates
- Session duration statistics
- Idle timeout frequency

### Audit Trail
- User login/logout events
- Session creation/revocation
- Failed authentication attempts

## Production Deployment

### Security Checklist
- [ ] Use RS256 JWT algorithm with proper key rotation
- [ ] Enable HTTPS with proper certificates
- [ ] Set secure cookie flags in production
- [ ] Configure proper CORS origins
- [ ] Set up monitoring and alerting
- [ ] Implement rate limiting
- [ ] Set up proper logging and audit trails

### Environment Variables
```env
# Production settings
ENVIRONMENT=production
COOKIE_SECURE=true
COOKIE_DOMAIN=.yourdomain.com
CORS_ALLOWED_ORIGINS=https://yourdomain.com
LOG_LEVEL=WARNING
```

### Key Rotation
1. Generate new RSA key pair
2. Update environment variables
3. Deploy with new keys
4. Old keys remain valid during overlap period
5. Remove old keys after overlap period

## Troubleshooting

### Common Issues

1. **CORS Errors**
   - Check CORS_ALLOWED_ORIGINS configuration
   - Verify credentials: true is set

2. **Cookie Issues**
   - Check cookie domain and path settings
   - Verify SameSite and Secure flags
   - Check browser cookie policies

3. **Token Refresh Failures**
   - Check refresh token cookie
   - Verify token family validation
   - Check absolute session timeout

4. **Multi-tab Sync Issues**
   - Verify BroadcastChannel support
   - Check for browser compatibility
   - Debug message passing

### Debug Mode
```env
LOG_LEVEL=DEBUG
```

This enables detailed logging for troubleshooting auth issues.

## Migration from NextAuth

If migrating from NextAuth:

1. Remove NextAuth dependencies
2. Update Providers component
3. Replace NextAuth hooks with custom auth hooks
4. Update API calls to use new auth system
5. Test all authentication flows

## Support

For issues or questions:
1. Check the troubleshooting section
2. Review logs for error details
3. Test with debug logging enabled
4. Create issue with detailed reproduction steps
