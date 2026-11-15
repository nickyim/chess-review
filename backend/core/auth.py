import jwt
import uuid
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, Tuple
from fastapi import HTTPException, Depends, Request, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from jose import JWTError, jwt as jose_jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from passlib.context import CryptContext

from .config import settings
from db.crud import get_user_by_id, get_user_by_email, create_user, update_device_session_activity
from db.database import get_db
from db.models import DeviceSession, RefreshTokenFamily

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Security
security = HTTPBearer(auto_error=False)

# ----------------------
# JWT Configuration
# ----------------------
def get_jwt_algorithm() -> str:
    """Get the JWT algorithm based on available keys"""
    return "RS256" if settings.use_rs256 else "HS256"

def get_jwt_signing_key() -> str:
    """Get the JWT signing key"""
    if settings.use_rs256:
        return settings.JWT_PRIVATE_KEY_PEM
    return settings.JWT_SIGNING_KEY

def get_jwt_verification_key() -> str:
    """Get the JWT verification key"""
    if settings.use_rs256:
        return settings.JWT_PUBLIC_KEY_PEM
    return settings.JWT_SIGNING_KEY

# ----------------------
# Token Creation & Validation
# ----------------------
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a JWT access token"""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.JWT_ACCESS_TTL_MINUTES))
    
    to_encode.update({
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "alg": get_jwt_algorithm(),
        "typ": "JWT"
    })
    
    return jose_jwt.encode(to_encode, get_jwt_signing_key(), algorithm=get_jwt_algorithm())

def create_refresh_token(session_id: str, family_id: str) -> str:
    """Create a refresh token"""
    expire = datetime.now(timezone.utc) + timedelta(days=settings.JWT_REFRESH_TTL_DAYS)
    
    payload = {
        "sub": session_id,
        "family": family_id,
        "type": "refresh",
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "alg": get_jwt_algorithm(),
        "typ": "JWT"
    }
    
    return jose_jwt.encode(payload, get_jwt_signing_key(), algorithm=get_jwt_algorithm())

def verify_access_token(token: str) -> Dict[str, Any]:
    """Verify and decode an access token"""
    try:
        payload = jose_jwt.decode(
            token, 
            get_jwt_verification_key(), 
            algorithms=[get_jwt_algorithm()],
            audience=settings.JWT_AUDIENCE,
            issuer=settings.JWT_ISSUER
        )
        
        # Ensure it's an access token
        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token type")
            
        return payload
    except JWTError as e:
        raise HTTPException(status_code=401, detail=f"Invalid token: {str(e)}")

def verify_refresh_token(token: str) -> Dict[str, Any]:
    """Verify and decode a refresh token"""
    try:
        payload = jose_jwt.decode(
            token, 
            get_jwt_verification_key(), 
            algorithms=[get_jwt_algorithm()],
            audience=settings.JWT_AUDIENCE,
            issuer=settings.JWT_ISSUER
        )
        
        # Ensure it's a refresh token
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token type")
            
        return payload
    except JWTError as e:
        raise HTTPException(status_code=401, detail=f"Invalid token: {str(e)}")

# ----------------------
# Session Management
# ----------------------
def create_device_session(
    db: Session, 
    user_id: int, 
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None
) -> Tuple[str, str, str]:
    """Create a new device session and return session_id, family_id, and refresh_token"""
    session_id = str(uuid.uuid4())
    family_id = str(uuid.uuid4())
    
    # Create refresh token
    refresh_token = create_refresh_token(session_id, family_id)
    refresh_token_hash = hashlib.sha256(refresh_token.encode()).hexdigest()
    
    # Calculate expiration
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.JWT_REFRESH_TTL_DAYS)
    
    # Create device session
    device_session = DeviceSession(
        user_id=user_id,
        session_id=session_id,
        refresh_token_hash=refresh_token_hash,
        user_agent=user_agent,
        ip_address=ip_address,
        expires_at=expires_at
    )
    
    # Create refresh token family
    token_family = RefreshTokenFamily(
        session_id=session_id,
        family_id=family_id
    )
    
    db.add(device_session)
    db.add(token_family)
    db.commit()
    
    return session_id, family_id, refresh_token

def validate_refresh_token(db: Session, refresh_token: str) -> Optional[DeviceSession]:
    """Validate a refresh token and return the associated device session"""
    try:
        payload = verify_refresh_token(refresh_token)
        session_id = payload.get("sub")
        family_id = payload.get("family")
        
        if not session_id or not family_id:
            return None
        
        # Check if session exists and is active
        device_session = db.query(DeviceSession).filter(
            DeviceSession.session_id == session_id,
            DeviceSession.is_active == True,
            DeviceSession.expires_at > datetime.now(timezone.utc)
        ).first()
        
        if not device_session:
            return None
        
        # Check if token family is revoked
        token_family = db.query(RefreshTokenFamily).filter(
            RefreshTokenFamily.family_id == family_id,
            RefreshTokenFamily.is_revoked == False
        ).first()
        
        if not token_family:
            return None
        
        # Verify refresh token hash
        refresh_token_hash = hashlib.sha256(refresh_token.encode()).hexdigest()
        if device_session.refresh_token_hash != refresh_token_hash:
            return None
        
        return device_session
        
    except Exception:
        return None

def rotate_refresh_token(db: Session, device_session: DeviceSession) -> Tuple[str, str]:
    """Rotate a refresh token and return new family_id and refresh_token"""
    # Revoke old family
    old_family = db.query(RefreshTokenFamily).filter(
        RefreshTokenFamily.session_id == device_session.session_id,
        RefreshTokenFamily.is_revoked == False
    ).first()
    
    if old_family:
        old_family.is_revoked = True
        old_family.revoked_at = datetime.now(timezone.utc)
    
    # Create new family and token
    new_family_id = str(uuid.uuid4())
    new_refresh_token = create_refresh_token(device_session.session_id, new_family_id)
    new_refresh_token_hash = hashlib.sha256(new_refresh_token.encode()).hexdigest()
    
    # Update device session
    device_session.refresh_token_hash = new_refresh_token_hash
    device_session.last_used_at = datetime.now(timezone.utc)
    
    # Create new token family
    new_token_family = RefreshTokenFamily(
        session_id=device_session.session_id,
        family_id=new_family_id
    )
    
    db.add(new_token_family)
    db.commit()
    
    return new_family_id, new_refresh_token

def revoke_device_session(db: Session, session_id: str) -> bool:
    """Revoke a device session"""
    device_session = db.query(DeviceSession).filter(
        DeviceSession.session_id == session_id
    ).first()
    
    if device_session:
        device_session.is_active = False
        
        # Revoke all token families for this session
        token_families = db.query(RefreshTokenFamily).filter(
            RefreshTokenFamily.session_id == session_id
        ).all()
        
        for family in token_families:
            family.is_revoked = True
            family.revoked_at = datetime.now(timezone.utc)
        
        db.commit()
        return True
    
    return False

def revoke_all_user_sessions(db: Session, user_id: int) -> int:
    """Revoke all sessions for a user"""
    device_sessions = db.query(DeviceSession).filter(
        DeviceSession.user_id == user_id,
        DeviceSession.is_active == True
    ).all()
    
    revoked_count = 0
    for session in device_sessions:
        if revoke_device_session(db, session.session_id):
            revoked_count += 1
    
    return revoked_count

# ----------------------
# Cookie Management
# ----------------------
def set_refresh_cookie(response: Response, refresh_token: str, max_age: int = None):
    """Set the refresh token as an HTTP-only cookie"""
    if max_age is None:
        max_age = settings.JWT_REFRESH_TTL_DAYS * 24 * 60 * 60  # Convert days to seconds
    
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        max_age=max_age,
        httponly=settings.COOKIE_HTTPONLY,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/api/auth",
        domain=settings.COOKIE_DOMAIN if settings.COOKIE_DOMAIN else None
    )

def clear_refresh_cookie(response: Response):
    """Clear the refresh token cookie"""
    response.delete_cookie(
        key="refresh_token",
        path="/api/auth",
        domain=settings.COOKIE_DOMAIN if settings.COOKIE_DOMAIN else None
    )

# ----------------------
# User Authentication
# ----------------------
def extract_access_token(request: Request) -> Optional[str]:
    """Extract access token from Authorization header or cookie"""
    auth_header = request.headers.get('authorization')
    if auth_header and auth_header.startswith('Bearer '):
        return auth_header.split('Bearer ')[1]
    # Fallback to cookie (optional; for access tokens, header is standard)
    token = request.cookies.get("access_token")
    return token

def get_current_user(
    request: Request,
    db: Session = Depends(get_db)
):
    """Get current user from JWT token (header or cookie) and DB"""
    token = extract_access_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="No credentials provided")
    payload = verify_access_token(token)
    user_id = payload.get("sub")
    session_id = payload.get("session_id")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = get_user_by_id(db, int(user_id))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    
    # Update session activity to reset idle timeout
    if session_id:
        update_device_session_activity(db, session_id)
    
    return user

def get_current_user_optional(
    request: Request,
    db: Session = Depends(get_db)
):
    """Get current user if available, otherwise return None"""
    try:
        return get_current_user(request, db)
    except HTTPException:
        return None
        
# ----------------------
# Password Utilities
# ----------------------
def hash_password(password: str) -> str:
    """Hash a password"""
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash"""
    return pwd_context.verify(plain_password, hashed_password)

# ----------------------
# Legacy Support (for existing code)
# ----------------------
def create_user_token(user_id: int, email: str) -> str:
    """Legacy function for creating user tokens - now creates access tokens"""
    data = {
        "sub": str(user_id), 
        "email": email,
        "type": "access"
    }
    return create_access_token(data)