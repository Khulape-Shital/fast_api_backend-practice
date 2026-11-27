from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os
from app.routers import auth_router as accounts, chat_router
 
from app.database import engine, Base

# Create database tables
Base.metadata.create_all(bind=engine)

app = FastAPI(title="SmartChat API", version="1.0.0")

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount media directory for file uploads
MEDIA_DIR = "media"
os.makedirs(MEDIA_DIR, exist_ok=True)
os.makedirs(os.path.join(MEDIA_DIR, "chat_files"), exist_ok=True)

app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")

# Include routers
app.include_router(accounts.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(chat_router.router, prefix="/api", tags=["Chat"])


@app.get("/")
async def root():
    return {"message": "SmartChat FastAPI Backend", "status": "running"}
