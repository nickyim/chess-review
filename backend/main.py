from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from api.routes import router
from core.config import settings
import logging
import time
from contextlib import asynccontextmanager

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper()),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    # Clean up resources on app shutdown
    logger.info("Shutting down Chess Review API...")

    # Clean up progress tracker sessions
    try:
        from core.progress import progress_tracker
        progress_tracker.cleanup_all_sessions()
        logger.info("Progress tracker cleaned up successfully")
    except Exception as e:
        logger.error(f"Error cleaning up progress tracker: {e}")

    # Stop pooled Stockfish processes
    try:
        from engine.stockfish_runner import engine_pool
        engine_pool.close()
        logger.info("Stockfish engine pool closed")
    except Exception as e:
        logger.error(f"Error closing Stockfish engine pool: {e}")

    logger.info("Shutdown complete")


app = FastAPI(
    title="Chess Review API", 
    version="1.0.0",
    docs_url="/docs" if settings.is_development else None,
    redoc_url="/redoc" if settings.is_development else None,
    lifespan=lifespan,
)

# Security middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Add security headers to all responses"""
    response = await call_next(request)
    
    # Security headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    
    # HSTS (only in production)
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    
    # CSP: this API only serves JSON, so lock everything down. The dev-only
    # Swagger/ReDoc pages load scripts/styles from a CDN, so relax for those.
    if settings.is_development and request.url.path in ("/docs", "/redoc", "/docs/oauth2-redirect"):
        csp_policy = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "img-src 'self' data: https://fastapi.tiangolo.com; "
            "frame-ancestors 'none'"
        )
    else:
        csp_policy = "default-src 'none'; frame-ancestors 'none'"
    response.headers["Content-Security-Policy"] = csp_policy
    
    return response

@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log all requests for observability"""
    start_time = time.time()
    
    # Log request
    logger.info(f"Request: {request.method} {request.url.path}", extra={
        "method": request.method,
        "path": request.url.path,
        "client_ip": request.client.host if request.client else None,
        "user_agent": request.headers.get("user-agent")
    })
    
    response = await call_next(request)
    
    # Log response
    process_time = time.time() - start_time
    logger.info(f"Response: {response.status_code} in {process_time:.3f}s", extra={
        "status_code": response.status_code,
        "process_time": process_time
    })
    
    return response

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "Accept"],
    expose_headers=["Retry-After"]
)

# Trusted host middleware (in production)
if settings.is_production:
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.allowed_hosts  # set ALLOWED_HOSTS in production
    )

# Include all routes
app.include_router(router)

@app.get("/")
async def root():
    return {"message": "Chess Review API is running!", "environment": settings.ENVIRONMENT}

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "environment": settings.ENVIRONMENT,
        "timestamp": time.time()
    }

@app.get("/.well-known/jwks.json")
async def jwks():
    """JSON Web Key Set endpoint for key rotation"""
    # For now, return empty JWKS (implement when using RS256)
    return {"keys": []}

# Error handlers
@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return JSONResponse(
        status_code=404,
        content={"detail": "Not found"}
    )

@app.exception_handler(500)
async def internal_error_handler(request: Request, exc):
    logger.error(f"Internal server error: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"}
    )
