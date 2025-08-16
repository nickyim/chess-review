# JWT/Session Flow Requirements - Complete Redesign

## Overview
This document outlines requirements for recreating the JWT/session authentication flow from scratch to fix the current redirect loop issues and implement a clean, working authentication system.

## Non-Negotiables

1. **Backend URL**: Must use `http://127.0.0.1:8000` (not localhost:8000)
2. **Frontend URL**: Must use `http://localhost:3000` 
3. **Google OAuth**: Must work properly with clean redirects
4. **No Middleware Conflicts**: Remove or simplify Next.js middleware to prevent redirect loops
5. **Simple State Management**: Avoid complex bootstrap/redirect logic in multiple places
6. **Cookie-Based Sessions**: Use httpOnly cookies for refresh tokens, not localStorage

## Current Issues to Fix

1. **Infinite redirect loops** between auth page and home page
2. **Multiple competing redirect logic** in AuthProvider and middleware
3. **Bootstrap timing issues** causing premature redirects
4. **Port conflicts** and base URL inconsistencies
5. **Complex authentication state management** causing race conditions

## Authentication Flow Requirements

### 1. User Authentication Journey
```
1. User visits protected route (e.g., /) 
2. If not authenticated → redirect to /auth
3. User clicks "Login with Google" 
4. Google OAuth flow completes
5. Backend creates/finds user and issues JWT tokens
6. Frontend stores tokens and redirects to intended page
7. User can access protected routes
```

### 2. Token Management
- **Access Token**: Short-lived (15 minutes), stored in memory/Redux
- **Refresh Token**: Long-lived (7 days), stored in httpOnly cookie
- **Automatic Refresh**: Background refresh before access token expires

### 3. Session Management
- **Device Sessions**: Track user sessions per device
- **Logout**: Clear tokens and revoke device session
- **Idle Timeout**: Optional idle warning and auto-logout

## Files to Change/Delete/Add

### Backend Changes

#### Files to Modify:
1. **`/backend/core/config.py`**
   - Update `CORS_ALLOWED_ORIGINS` to use `http://127.0.0.1:8000,http://localhost:3000`
   - Set proper cookie settings for development

2. **`/backend/api/routes/auth.py`**
   - Simplify Google OAuth flow
   - Ensure redirect to `http://localhost:3000/?access_token=...`
   - Remove complex session management (keep it simple)

3. **`/backend/main.py`**
   - Ensure proper CORS setup
   - Add health endpoint if missing

#### Files to Keep As-Is:
- `/backend/core/auth.py` - JWT creation/validation logic is good
- `/backend/db/` - Database models and CRUD are fine
- All game-related routes and functionality

### Frontend Changes

#### Files to Delete:
1. **`/frontend/lib/auth.ts`** - Remove NextAuth completely
2. **`/frontend/app/api/auth/[...nextauth]/route.ts`** - Remove NextAuth API routes
3. **`/frontend/types/next-auth.d.ts`** - Remove NextAuth types
4. **`/frontend/middleware.ts`** - Remove or drastically simplify

#### Files to Create:
1. **`/frontend/lib/auth-client.ts`** - Simple auth utilities without NextAuth
2. **`/frontend/components/AuthGuard.tsx`** - Simple route protection component
3. **`/frontend/hooks/useAuth.ts`** - Custom auth hook for components

#### Files to Modify:
1. **`/frontend/components/AuthProvider.tsx`**
   - Simplify to only handle token management
   - Remove complex bootstrap and redirect logic
   - Use simple useEffect for token hydration

2. **`/frontend/lib/slices/authSlice.ts`**
   - Keep existing structure but simplify selectors
   - Fix isAuthenticated logic to be more robust

3. **`/frontend/app/auth/page.tsx`**
   - Remove NextAuth signIn calls
   - Use simple window.location.href for Google OAuth
   - Remove all redirect logic (let AuthProvider handle it)

4. **`/frontend/app/page.tsx`**
   - Keep existing structure
   - Ensure it shows loading state properly

5. **`/frontend/app/layout.tsx`**
   - Remove NextAuth SessionProvider
   - Keep Redux Provider and AuthProvider

6. **`/frontend/components/Navbar.tsx`**
   - Keep existing structure

#### Files to Keep As-Is:
- All game-related components and pages
- GameHistory, GameInput components
- All styling files

### Environment Configuration

#### Backend `.env`:
```env
# Database
DATABASE_URL=postgresql://user:password@localhost/chess_review

# JWT
JWT_SIGNING_KEY=your-secure-key-here
JWT_ACCESS_TTL_MINUTES=15
JWT_REFRESH_TTL_DAYS=7

# Google OAuth
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
GOOGLE_OAUTH_REDIRECT_URI=http://127.0.0.1:8000/api/auth/google/callback
FRONTEND_REDIRECT_URL=http://localhost:3000

# CORS
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

#### Frontend `.env.local`:
```env
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
NEXT_PUBLIC_APP_URL=http://localhost:3000
```

## Implementation Strategy

### Phase 1: Backend Cleanup
1. Update backend config for correct URLs
2. Simplify Google OAuth flow in auth routes
3. Ensure tokens are properly returned to frontend
4. Test backend endpoints with curl/Postman

### Phase 2: Frontend Cleanup  
1. Remove NextAuth completely
2. Delete complex middleware
3. Create simple auth utilities
4. Test basic token storage and API calls

### Phase 3: Authentication Flow
1. Implement simple AuthProvider with token management
2. Create basic auth page with Google OAuth button
3. Test complete OAuth flow
4. Ensure proper redirects after login

### Phase 4: Route Protection
1. Create simple AuthGuard component
2. Protect routes that need authentication
3. Handle loading states properly
4. Test navigation between pages

### Phase 5: Polish
1. Add proper error handling
2. Add logout functionality
3. Test idle timeout (optional)
4. Add proper loading indicators

## Success Criteria

1. ✅ User can click "Login with Google" and complete OAuth flow
2. ✅ After login, user is redirected to home page (`/`) 
3. ✅ Home page shows GameHistory and GameInput components
4. ✅ Navbar shows user email and logout button
5. ✅ User can navigate between pages without login loops
6. ✅ User can logout and be redirected to auth page
7. ✅ Protected routes redirect unauthenticated users to `/auth`
8. ✅ No infinite redirect loops or race conditions
9. ✅ Clean console with no authentication errors
10. ✅ Tokens refresh automatically in background

## Architecture Principles

1. **Single Source of Truth**: AuthProvider manages all auth state
2. **Simple Redirects**: Only AuthProvider handles redirects
3. **Clean Separation**: Auth logic separate from business logic
4. **Error Resilience**: Graceful handling of network/auth errors
5. **Development Friendly**: Easy to debug and understand
6. **Production Ready**: Secure token handling and CSRF protection

## Timeline Estimate

- **Phase 1**: 2-3 hours (Backend cleanup)
- **Phase 2**: 2-3 hours (Frontend cleanup) 
- **Phase 3**: 3-4 hours (Auth flow implementation)
- **Phase 4**: 2-3 hours (Route protection)
- **Phase 5**: 1-2 hours (Polish)

**Total**: 10-15 hours of focused development

## Risk Mitigation

1. **Backup Current State**: Create git branch before starting
2. **Incremental Testing**: Test each phase before proceeding
3. **Rollback Plan**: Keep current working backend as fallback
4. **Documentation**: Document new auth flow for future maintenance
