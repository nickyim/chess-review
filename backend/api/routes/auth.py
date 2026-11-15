# backend/api/routes/auth.py
from fastapi import APIRouter, status, HTTPException, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session
from typing import Optional, List
import logging, requests
from datetime import datetime
from urllib.parse import urlencode
from db import User
from db.database import get_db
from db.crud import get_user_by_email, create_user, update_user_last_login, get_user_device_sessions, get_user_by_id
from core.auth import (
    create_access_token, create_device_session, validate_refresh_token,
    rotate_refresh_token, revoke_device_session, revoke_all_user_sessions,
    set_refresh_cookie, clear_refresh_cookie, get_current_user,
    hash_password, verify_password
)
from core.config import settings
from core.rate_limit import per_ip_limit

# Setup logging
logger = logging.getLogger(__name__)

router = APIRouter()

login_limit = per_ip_limit(settings.RATE_LIMIT_LOGIN_PER_MIN)
refresh_limit = per_ip_limit(settings.RATE_LIMIT_REFRESH_PER_MIN)

# ----------------------
# Request/Response Models
# ----------------------
class LoginRequest(BaseModel):
    email: EmailStr
    password: Optional[str] = None  # For future password auth
    remember_me: bool = False

class RegisterRequest(BaseModel):
    email: EmailStr
    name: str
    password: Optional[str] = None  # For future password auth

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
@router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK, dependencies=[Depends(login_limit)])
async def login(
    request: LoginRequest,
    req: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    """Login user and create device session"""
    try:
        # Get or create user (for now, auto-create on first login)
        user = get_user_by_email(db, request.email)
        if not user:
            # Auto-create user for now (can be changed to require registration)
            user = create_user(db, request.email, request.email.split('@')[0])
        
        # Update last login
        update_user_last_login(db, user.id)
        
        # Get client info
        user_agent = req.headers.get("user-agent")
        ip_address = req.client.host if req.client else None
        
        # Create device session
        session_id, family_id, refresh_token = create_device_session(
            db, user.id, user_agent, ip_address
        )
        
        # Create access token
        access_token_data = {
            "sub": str(user.id),
            "email": user.email,
            "roles": user.roles or [],
            "tenant_id": user.tenant_id,
            "session_id": session_id,
            "type": "access"
        }
        
        access_token = create_access_token(access_token_data)
        
        # Set refresh token cookie
        max_age = settings.JWT_REFRESH_TTL_DAYS * 24 * 60 * 60
        if not request.remember_me:
            max_age = 24 * 60 * 60  # 1 day if not remember me
        
        set_refresh_cookie(response, refresh_token, max_age)
        
        # Log successful login
        logger.info(f"User {user.email} logged in successfully", extra={
            "user_id": user.id,
            "session_id": session_id,
            "ip_address": ip_address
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
        
    except Exception as e:
        logger.error(f"Login failed for {request.email}: {str(e)}")
        raise HTTPException(status_code=401, detail="Login failed")

GOOGLE_CLIENT_ID = settings.GOOGLE_CLIENT_ID
GOOGLE_CLIENT_SECRET = settings.GOOGLE_CLIENT_SECRET
GOOGLE_OAUTH_REDIRECT_URI = settings.GOOGLE_OAUTH_REDIRECT_URI

@router.get("/google")
async def google_oauth_init():
    """Redirect to Google OAuth consent"""
    query = urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID,
        "response_type": "code",
        "scope": "openid email profile",
        "redirect_uri": settings.GOOGLE_OAUTH_REDIRECT_URI,
        "access_type": "offline",
        "prompt": "consent"
    })
    url = f"https://accounts.google.com/o/oauth2/v2/auth?{query}"
    return RedirectResponse(url)
    
@router.get("/google/callback")
async def google_oauth_callback(request: Request, response: Response, db: Session = Depends(get_db)):
    """Handle Google OAuth callback, exchange code for token, log user in, set cookies"""
    code = request.query_params.get("code")
    if not code:
        raise HTTPException(status_code=400, detail="No code provided")

    # Exchange code for token
    token_resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri": GOOGLE_OAUTH_REDIRECT_URI,
            "grant_type": "authorization_code"
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    token_json = token_resp.json()
    access_token = token_json.get("access_token")
    id_token = token_json.get("id_token")
    if not access_token or not id_token:
        raise HTTPException(status_code=400, detail="Failed to get tokens from Google")

    # Get user info
    user_resp = requests.get(
        "https://www.googleapis.com/oauth2/v2/userinfo",
        headers={"Authorization": f"Bearer {access_token}"}
    )
    user_json = user_resp.json()
    email = user_json.get("email")
    name = user_json.get("name")
    if not email:
        raise HTTPException(status_code=400, detail="Google user info missing email")

    # Get or create local user
    user = get_user_by_email(db, email)
    if not user:
        user = create_user(db, email, name or email.split("@")[0])

    update_user_last_login(db, user.id)

    # Create device session and access token
    user_agent = request.headers.get("user-agent")
    ip_address = request.client.host if request.client else None
    session_id, family_id, refresh_token = create_device_session(db, user.id, user_agent, ip_address)
    access_token_data = {
        "sub": str(user.id),
        "email": user.email,
        "roles": user.roles or [],
        "tenant_id": user.tenant_id,
        "session_id": session_id,
        "type": "access"
    }
    access_token = create_access_token(access_token_data)

    # Set refresh token cookie
    set_refresh_cookie(response, refresh_token)

    # Redirect to frontend with access token
    frontend_url = f"{settings.FRONTEND_REDIRECT_URL}?access_token={access_token}"
    return RedirectResponse(frontend_url)
    
@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(login_limit)])
async def register(
    request: RegisterRequest,
    req: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    """Register a new user"""
    try:
        # Check if user already exists
        existing_user = get_user_by_email(db, request.email)
        if existing_user:
            raise HTTPException(status_code=400, detail="User already exists")
        
        # Create user
        user = create_user(db, request.email, request.name)
        
        # Update last login
        update_user_last_login(db, user.id)
        
        # Get client info
        user_agent = req.headers.get("user-agent")
        ip_address = req.client.host if req.client else None
        
        # Create device session
        session_id, family_id, refresh_token = create_device_session(
            db, user.id, user_agent, ip_address
        )
        
        # Create access token
        access_token_data = {
            "sub": str(user.id),
            "email": user.email,
            "roles": user.roles or [],
            "tenant_id": user.tenant_id,
            "session_id": session_id,
            "type": "access"
        }
        
        access_token = create_access_token(access_token_data)
        
        # Set refresh token cookie
        set_refresh_cookie(response, refresh_token)
        
        logger.info(f"User {user.email} registered successfully", extra={
            "user_id": user.id,
            "session_id": session_id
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
        logger.error(f"Registration failed for {request.email}: {str(e)}")
        raise HTTPException(status_code=400, detail="Registration failed")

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
        session_age = (datetime.utcnow() - device_session.created_at).total_seconds() / 3600
        if session_age > settings.JWT_ABSOLUTE_TTL_HOURS:
            # Revoke session due to absolute timeout
            revoke_device_session(db, device_session.session_id)
            clear_refresh_cookie(response)
            raise HTTPException(status_code=401, detail="Session expired - please sign in again")
        
        # Check idle timeout
        idle_time = (datetime.utcnow() - device_session.last_used_at).total_seconds() / 60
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
@router.post("/register-legacy", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register_legacy(req: RegisterRequest):
    """Legacy registration endpoint for backward compatibility"""
    db = get_db()
    try:
        user = db.query(User).filter(User.email == req.email).first()
        if not user:
            user = User(email=req.email, name=req.name)
            db.add(user)
            db.commit()
            db.refresh(user)
        
        from core.auth import create_user_token
        token = create_user_token(user.id, user.email)
        return TokenResponse(
            access_token=token,
            expires_in=settings.JWT_ACCESS_TTL_MINUTES * 60,
            user={
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "roles": user.roles or [],
                "tenant_id": user.tenant_id
            }
        )
    finally:
        db.close()
