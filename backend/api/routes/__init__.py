# backend/api/routes/__init__.py
from fastapi import APIRouter
from .auth import router as auth_router
from .users import router as users_router
from .games import router as games_router
from .classify import router as classify_router

router = APIRouter()
router.include_router(auth_router,  prefix="/api/auth",  tags=["Auth"])
router.include_router(users_router, prefix="/api/users", tags=["Users"])
router.include_router(games_router, prefix="/api/games", tags=["Games"])
router.include_router(classify_router, prefix="/api/classify", tags=["Classify"])
