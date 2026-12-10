# Creates the FastAPI application instance
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from router.router import router
from google.google_router import router as google_router
from config import GOOGLE_ENVIRONMENT, GOOGLE_REDIRECT_URI
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
logger.info(
    "Google OAuth environment=%s redirect_uri=%s",
    GOOGLE_ENVIRONMENT,
    GOOGLE_REDIRECT_URI,
)
# FastAPI mein CORS handling enable karna.
from fastapi.middleware.cors import CORSMiddleware

from fastapi import FastAPI;
import os
fastapi_app = FastAPI();
fastapi_app.include_router(router)
fastapi_app.include_router(google_router)

# Allow frontend to communicate with backend using CORS, including error responses.
app = CORSMiddleware(
    app=fastapi_app,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5501",
        "http://127.0.0.1:5501",
        "https://ai-agent-wine-nine.vercel.app",
        *( [os.getenv("FRONTEND_URL")] if os.getenv("FRONTEND_URL") else [] )
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)




