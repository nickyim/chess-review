from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.routes import router  # This includes /api/auth and /api/game

app = FastAPI(title="Chess Review API", version="1.0.0")

# CORS config (allowing local frontend dev)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include all /api/... routes
app.include_router(router)

@app.get("/")
async def root():
    return {"message": "Chess Review API is running!"}
