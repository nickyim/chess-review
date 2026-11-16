import os
import secrets
from typing import List
from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "postgresql://user:password@localhost/chess_review"
    
    # Legacy Secret Key (for backward compatibility)
    SECRET_KEY: str = "dev-secret-key-change-in-production"
    
    # JWT Settings
    JWT_ISSUER: str = "chess-review-api"
    JWT_AUDIENCE: str = "chess-review-client"
    JWT_ACCESS_TTL_MINUTES: int = 12  # 12 minutes for access tokens
    JWT_REFRESH_TTL_DAYS: int = 21  # 21 days for refresh tokens
    JWT_ABSOLUTE_TTL_HOURS: int = 10  # 10 hours absolute session timeout
    
    # JWT Keys (RS256 preferred, fallback to HS256)
    JWT_PRIVATE_KEY_PEM: str = ""
    JWT_PUBLIC_KEY_PEM: str = ""
    JWT_SIGNING_KEY: str = "dev-secret-key-change-in-production"  # Fallback for HS256
    
    # Cookie Settings
    COOKIE_DOMAIN: str = ""
    COOKIE_SECURE: bool = True
    COOKIE_SAMESITE: str = "Lax"
    COOKIE_HTTPONLY: bool = True
    
    # CORS Settings
    CORS_ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000,http://127.0.0.1:8000"
    
    # Hosts the API accepts in production (comma-separated Host header values)
    ALLOWED_HOSTS: str = "localhost,127.0.0.1"

    # Security
    CSRF_SECRET: str = "dev-csrf-secret-change-in-production"
    RATE_LIMIT_LOGIN_PER_MIN: int = 5
    RATE_LIMIT_REFRESH_PER_MIN: int = 10
    
    # Idle timeout settings (frontend will handle, but backend validates)
    IDLE_TIMEOUT_MINUTES: int = 15
    IDLE_WARNING_SECONDS: int = 90
    
    # Environment
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"
    
    # Bot protection (optional)
    BOT_PROTECTION_SITEKEY: str = ""

    # Chess engine
    # Max concurrent Stockfish processes, per API process and per worker process
    # (each worker splits a game into this many contiguous blocks). Keep it at or
    # below the machine's performance-core count minus one. Benchmarked on an
    # 8-core Apple Silicon Mac (4P + 4E): 2 → ~47 s, 4 → ~46 s, 6 → ~36 s per
    # 73-ply game, with high run-to-run variance; extra engines land on efficiency
    # cores and gain little. Raise it on servers with more performance cores.
    STOCKFISH_POOL_SIZE: int = 2
    # Search limit: a node budget per position when > 0, otherwise fixed depth.
    STOCKFISH_NODES: int = 1_000_000
    STOCKFISH_DEPTH: int = 20
    STOCKFISH_ACQUIRE_TIMEOUT_SECONDS: float = 30.0

    # Analysis rate limits (per user)
    RATE_LIMIT_MOVE_ANALYSIS_PER_MIN: int = 30
    RATE_LIMIT_GAME_ANALYSIS_PER_MIN: int = 5
    RATE_LIMIT_CLASSIFY_PER_MIN: int = 120
    # "postgres" (shared across API processes) or "memory" (single process only)
    RATE_LIMIT_BACKEND: str = "postgres"

    # Analysis job queue / workers
    ANALYSIS_MAX_ACTIVE_JOBS_PER_USER: int = 3
    ANALYSIS_MAX_ATTEMPTS: int = 3
    WORKER_LEASE_SECONDS: int = 60          # job is re-queued if its worker is silent this long
    WORKER_HEARTBEAT_SECONDS: float = 10.0  # how often a worker renews its lease
    WORKER_ATTEMPT_TIMEOUT_SECONDS: int = 300  # per-attempt cap
    WORKER_POLL_SECONDS: float = 1.0        # idle wait between claim attempts

    # Google OAuth
    GOOGLE_CLIENT_ID: str
    GOOGLE_CLIENT_SECRET: str
    GOOGLE_OAUTH_REDIRECT_URI: str
    FRONTEND_REDIRECT_URL: str
    
    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT.lower() == "development"
    
    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"
    
    @property
    def cors_origins(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ALLOWED_ORIGINS.split(",")]
    
    @property
    def allowed_hosts(self) -> List[str]:
        return [h.strip() for h in self.ALLOWED_HOSTS.split(",") if h.strip()]

    @property
    def use_rs256(self) -> bool:
        return bool(self.JWT_PRIVATE_KEY_PEM and self.JWT_PUBLIC_KEY_PEM)
    
    @model_validator(mode="after")
    def _refuse_dev_secrets_in_production(self) -> "Settings":
        if not self.is_production:
            return self
        insecure = [
            name for name in ("SECRET_KEY", "CSRF_SECRET")
            if getattr(self, name) in _DEV_SECRET_DEFAULTS
        ]
        if not self.use_rs256 and self.JWT_SIGNING_KEY in _DEV_SECRET_DEFAULTS:
            insecure.append("JWT_SIGNING_KEY")
        if insecure:
            raise ValueError(
                "Refusing to start in production with development default secrets: "
                + ", ".join(insecure)
            )
        if not self.COOKIE_SECURE:
            raise ValueError("COOKIE_SECURE must be true in production")
        return self

    class Config:
        env_file = ".env"


_DEV_SECRET_DEFAULTS = {
    "",
    "dev-secret-key-change-in-production",
    "dev-csrf-secret-change-in-production",
}


settings = Settings()
