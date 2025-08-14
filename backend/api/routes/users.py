# backend/api/routes/users.py
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, EmailStr
from core.auth import get_current_user
from db import User  # your ORM model
from db.database import SessionLocal

router = APIRouter()

class UserCreate(BaseModel):
    email: EmailStr
    name: str

class UserOut(BaseModel):
    id: int
    email: EmailStr
    name: str

@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(req: UserCreate):
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == req.email).first()
        if existing:
            # 409 is also reasonable; 200-with-existing is sometimes acceptable
            return UserOut(id=existing.id, email=existing.email, name=existing.name)
        user = User(email=req.email, name=req.name)
        db.add(user)
        db.commit()
        db.refresh(user)
        return UserOut(id=user.id, email=user.email, name=user.name)
    finally:
        db.close()

@router.get("/me", response_model=UserOut)
async def me(current_user = Depends(get_current_user)):
    return UserOut(id=current_user.id, email=current_user.email, name=current_user.name)
