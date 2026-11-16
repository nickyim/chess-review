# backend/api/routes/auth.py
from fastapi import APIRouter, status, HTTPException, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import Optional, List
import logging, secrets
from datetime import datetime, timezone
from urllib.parse import urlencode
from db import User
from db.database import get_db
from db.crud import (
    update_user_last_login, get_user_device_sessions, get_user_by_id,
    get_or_create_user_for_identity, IdentityConflictError,
)
from core.auth import (
    create_access_token, create_device_session, validate_refresh_token,
    rotate_refresh_token, revoke_device_session, revoke_all_user_sessions,
    set_refresh_cookie, clear_refresh_cookie, get_current_user,
)
from core.oauth import get_provider, OAuthError
from core.config import settings
from core.rate_limit import per_ip_limit

# Setup logging
logger = logging.getLogger(__name__)

router = APIRouter()

login_limit = per_ip_limit(settings.RATE_LIMIT_LOGIN_PER_MIN, bucket="login")
refresh_limit = per_ip_limit(settings.RATE_LIMIT_REFRESH_PER_MIN, bucket="refresh")

# ----------------------
# Request/Response Models
# ----------------------
class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: dict

class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = None  # Can be in cookie or body

class DeviceSessionResponse(BaseModel):
    session_id: str
    user_agent: Optional[str]
    ip_address: Optional[str]
    location_data: Optional[dict]
    created_at: str
    last_used_at: str
    expires_at: str

class RevokeSessionRequest(BaseModel):
    session_id: str

class UserProfileResponse(BaseModel):
    id: int
    email: str
    name: str
    roles: List[str]
    tenant_id: Optional[str]
    created_at: str
    last_login_at: Optional[str]

# ----------------------
# Auth Endpoints
# ----------------------
# ----------------------
# OAuth login
# ----------------------
# Login is OAuth-only. Each provider gets two thin routes that call the shared
# helpers below; the routes keep their URLs because the callback URL is
# registered in the provider's console (e.g. Google Cloud).

OAUTH_STATE_COOKIE = "oauth_state"
OAUTH_STATE_MAX_AGE = 10 * 60  # seconds the user has to finish the consent screen


def _frontend_redirect(**params) -> RedirectResponse:
    base = settings.FRONTEND_REDIRECT_URL.rstrip("/")
    # Errors go to the sign-in page, which knows how to display them.
    path = "/auth" if "error" in params else ""
    query = f"?{urlencode(params)}" if params else ""
    return RedirectResponse(f"{base}{path}{query}", status_code=302)


def _start_oauth(provider_name: str) -> RedirectResponse:
    provider = get_provider(provider_name)
    state = secrets.token_urlsafe(32)
    redirect = RedirectResponse(provider.authorization_url(state), status_code=302)
    # Bound to this browser: the callback must present the same value, which
    # stops an attacker from logging a victim into the attacker's account (login CSRF).
    redirect.set_cookie(
        OAUTH_STATE_COOKIE,
        f"{provider_name}:{state}",
        max_age=OAUTH_STATE_MAX_AGE,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",  # must survive the top-level redirect back from the provider
        path="/api/auth",
    )
    return redirect


def _finish_oauth(provider_name: str, request: Request, db: Session) -> RedirectResponse:
    provider = get_provider(provider_name)

    if request.query_params.get("error"):
        # User cancelled on the consent screen, or the provider refused.
        return _clear_state(_frontend_redirect(error="oauth_cancelled"))

    expected = request.cookies.get(OAUTH_STATE_COOKIE, "")
    returned = request.query_params.get("state", "")
    if not returned or not secrets.compare_digest(expected, f"{provider_name}:{returned}"):
        logger.warning("OAuth state mismatch for %s", provider_name)
        return _clear_state(_frontend_redirect(error="oauth_state"))

    code = request.query_params.get("code")
    if not code:
        return _clear_state(_frontend_redirect(error="oauth_failed"))

    try:
        profile = provider.fetch_profile(code)
    except OAuthError:
        logger.exception("OAuth profile fetch failed for %s", provider_name)
        return _clear_state(_frontend_redirect(error="oauth_failed"))

    if not profile.email or not profile.email_verified:
        return _clear_state(_frontend_redirect(error="email_unverified"))

    try:
        user = get_or_create_user_for_identity(
            db, profile.provider, profile.subject, profile.email, profile.name
        )
    except IdentityConflictError:
        return _clear_state(_frontend_redirect(error="account_exists"))

    if not user.is_active:
        return _clear_state(_frontend_redirect(error="account_disabled"))

    update_user_last_login(db, user.id)

    user_agent = request.headers.get("user-agent")
    ip_address = request.client.host if request.client else None
    session_id, family_id, refresh_token = create_device_session(db, user.id, user_agent, ip_address)
    access_token = create_access_token({
        "sub": str(user.id),
        "email": user.email,
        "roles": user.roles or [],
        "tenant_id": user.tenant_id,
        "session_id": session_id,
        "type": "access",
    })

    logger.info("User %s logged in via %s", user.id, provider_name)

    redirect = _frontend_redirect(access_token=access_token)
    # Set cookies on the response we actually return; cookies set on an injected
    # `Response` are discarded when a route returns its own Response object.
    set_refresh_cookie(redirect, refresh_token)
    return _clear_state(redirect)


def _clear_state(response: RedirectResponse) -> RedirectResponse:
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/api/auth")
    return response


@router.get("/google", dependencies=[Depends(login_limit)])
def google_oauth_init():
    """Redirect to Google's consent screen."""
    return _start_oauth("google")


@router.get("/google/callback")
def google_oauth_callback(request: Request, db: Session = Depends(get_db)):
    """Handle Google's redirect back: verify, log the user in, return to the frontend."""
    return _finish_oauth("google", request, db)

@router.post("/refresh", response_model=TokenResponse, dependencies=[Depends(refresh_limit)])
async def refresh_token(
    req: Request,
    response: Response,
    db: Session = Depends(get_db),
    request: RefreshRequest = RefreshRequest()  # Default empty request
):
    """Refresh access token using refresh token"""
    try:
        # Get refresh token from cookie or request body
        refresh_token = request.refresh_token
        if not refresh_token:
            refresh_token = req.cookies.get("refresh_token")
        
        if not refresh_token:
            raise HTTPException(status_code=401, detail="No refresh token provided")
        
        # Validate refresh token
        device_session = validate_refresh_token(db, refresh_token)
        if not device_session:
            raise HTTPException(status_code=401, detail="Invalid refresh token")
        
        # Check absolute session timeout
        session_age = (datetime.now(timezone.utc) - device_session.created_at).total_seconds() / 3600
        if session_age > settings.JWT_ABSOLUTE_TTL_HOURS:
            # Revoke session due to absolute timeout
            revoke_device_session(db, device_session.session_id)
            clear_refresh_cookie(response)
            raise HTTPException(status_code=401, detail="Session expired - please sign in again")
        
        # Check idle timeout
        idle_time = (datetime.now(timezone.utc) - device_session.last_used_at).total_seconds() / 60
        if idle_time > settings.IDLE_TIMEOUT_MINUTES:
            # Revoke session due to idle timeout
            revoke_device_session(db, device_session.session_id)
            clear_refresh_cookie(response)
            raise HTTPException(status_code=401, detail="Session timed out due to inactivity - please sign in again")
        
        # Get user
        user = get_user_by_id(db, device_session.user_id)
        if not user or not user.is_active:
            raise HTTPException(status_code=401, detail="User not found or inactive")
        
        # Rotate refresh token
        new_family_id, new_refresh_token = rotate_refresh_token(db, device_session)
        
        # Create new access token
        access_token_data = {
            "sub": str(user.id),
            "email": user.email,
            "roles": user.roles or [],
            "tenant_id": user.tenant_id,
            "session_id": device_session.session_id,
            "type": "access"
        }
        
        access_token = create_access_token(access_token_data)
        
        # Set new refresh token cookie
        set_refresh_cookie(response, new_refresh_token)
        
        logger.info(f"Token refreshed for user {user.email}", extra={
            "user_id": user.id,
            "session_id": device_session.session_id
        })
        
        return TokenResponse(
            access_token=access_token,
            expires_in=settings.JWT_ACCESS_TTL_MINUTES * 60,
            user={
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "roles": user.roles or [],
                "tenant_id": user.tenant_id
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Token refresh failed: {str(e)}")
        raise HTTPException(status_code=401, detail="Token refresh failed")

@router.post("/logout", status_code=status.HTTP_200_OK)
async def logout(
    req: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Logout user and revoke current session"""
    try:
        # Get refresh token from cookie
        refresh_token = req.cookies.get("refresh_token")
        
        if refresh_token:
            # Validate and revoke the session
            device_session = validate_refresh_token(db, refresh_token)
            if device_session:
                revoke_device_session(db, device_session.session_id)
        
        # Clear refresh token cookie
        clear_refresh_cookie(response)
        
        logger.info(f"User {current_user.email} logged out", extra={
            "user_id": current_user.id
        })
        
        return {"message": "Logged out successfully"}
        
    except Exception as e:
        logger.error(f"Logout failed: {str(e)}")
        # Still clear the cookie even if there's an error
        clear_refresh_cookie(response)
        return {"message": "Logged out successfully"}

@router.post("/logout-all", status_code=status.HTTP_200_OK)
async def logout_all_devices(
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Logout user from all devices"""
    try:
        # Revoke all sessions for the user
        revoked_count = revoke_all_user_sessions(db, current_user.id)
        
        # Clear refresh token cookie
        clear_refresh_cookie(response)
        
        logger.info(f"User {current_user.email} logged out from all devices", extra={
            "user_id": current_user.id,
            "revoked_sessions": revoked_count
        })
        
        return {"message": f"Logged out from {revoked_count} devices"}
        
    except Exception as e:
        logger.error(f"Logout all devices failed: {str(e)}")
        clear_refresh_cookie(response)
        return {"message": "Logged out successfully"}

# ----------------------
# Device Management
# ----------------------
@router.get("/sessions", response_model=List[DeviceSessionResponse])
async def get_device_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get all active device sessions for the current user"""
    try:
        sessions = get_user_device_sessions(db, current_user.id)
        
        return [
            DeviceSessionResponse(
                session_id=session.session_id,
                user_agent=session.user_agent,
                ip_address=session.ip_address,
                location_data=session.location_data,
                created_at=session.created_at.isoformat(),
                last_used_at=session.last_used_at.isoformat(),
                expires_at=session.expires_at.isoformat()
            )
            for session in sessions
        ]
        
    except Exception as e:
        logger.error(f"Failed to get device sessions: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to get device sessions")

@router.post("/sessions/revoke", status_code=status.HTTP_200_OK)
async def revoke_device_session_endpoint(
    request: RevokeSessionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Revoke a specific device session"""
    try:
        # Get the session and verify it belongs to the current user
        sessions = get_user_device_sessions(db, current_user.id)
        session_ids = [s.session_id for s in sessions]
        
        if request.session_id not in session_ids:
            raise HTTPException(status_code=404, detail="Session not found")
        
        # Revoke the session
        success = revoke_device_session(db, request.session_id)
        
        if success:
            logger.info(f"User {current_user.email} revoked session {request.session_id}", extra={
                "user_id": current_user.id,
                "session_id": request.session_id
            })
            return {"message": "Session revoked successfully"}
        else:
            raise HTTPException(status_code=404, detail="Session not found")
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to revoke session: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to revoke session")

# ----------------------
# User Profile
# ----------------------
@router.get("/profile", response_model=UserProfileResponse)
async def get_user_profile(
    current_user: User = Depends(get_current_user)
):
    return UserProfileResponse(
        id=current_user.id,
        email=current_user.email,
        name=current_user.name,
        roles=current_user.roles or [],
        tenant_id=current_user.tenant_id,
        created_at=current_user.created_at.isoformat(),
        last_login_at=current_user.last_login_at.isoformat() if current_user.last_login_at else None
    )# ----------------------
# Legacy Support
# ----------------------
