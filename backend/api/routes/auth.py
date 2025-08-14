# backend/api/routes/auth.py
from fastapi import APIRouter, status
from pydantic import BaseModel, EmailStr
from db import User
from db.database import SessionLocal
from core.auth import create_user_token

router = APIRouter()

class RegisterRequest(BaseModel):
    email: EmailStr
    name: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(req: RegisterRequest):
    """Optionally: create user and immediately return a JWT."""
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == req.email).first()
        if not user:
            user = User(email=req.email, name=req.name)
            db.add(user)
            db.commit()
            db.refresh(user)
        token = create_user_token(user.id, user.email)
        return TokenResponse(access_token=token)
    finally:
        db.close()
