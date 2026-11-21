# backend/api/routes/users.py
from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr
from core.auth import get_current_user

router = APIRouter()

class UserOut(BaseModel):
    id: int
    email: EmailStr
    name: str

@router.get("/me", response_model=UserOut)
async def me(current_user = Depends(get_current_user)):
    return UserOut(id=current_user.id, email=current_user.email, name=current_user.name)
