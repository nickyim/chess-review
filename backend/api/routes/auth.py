from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from db import get_user_by_id
from core.auth import create_user_token, get_current_user

router = APIRouter(prefix="/api/auth", tags=["Auth"])

class CreateUserRequest(BaseModel):
    email: str
    name: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

@router.post("/create-user", response_model=TokenResponse)
async def create_user(request: CreateUserRequest):
    """Create a new user and return a JWT token"""
    from db import User
    from db.database import SessionLocal
    
    db = SessionLocal()
    try:
        # Check if user already exists
        existing_user = db.query(User).filter(User.email == request.email).first()
        if existing_user:
            # If user exists, return token for existing user
            token = create_user_token(existing_user.id, existing_user.email)
            return TokenResponse(access_token=token)
        
        # Create new user
        user = User(email=request.email, name=request.name)
        db.add(user)
        db.commit()
        db.refresh(user)
        
        token = create_user_token(user.id, user.email)
        return TokenResponse(access_token=token)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

@router.get("/me")
async def get_current_user_info(current_user = Depends(get_current_user)):
    """Get current user information"""
    return {
        "id": current_user.id,
        "email": current_user.email,
        "name": current_user.name
    } 