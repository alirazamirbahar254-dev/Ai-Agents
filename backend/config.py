import os

# the name of model we are using for the LLM
# MODEL_NAME = "nvidia/nemotron-3-ultra-550b-a55b"
# MODEL_NAME = "openai/gpt-oss-120b"
# MODEL_NAME = "nvidia/nemotron-3.5-lightning:free"
MODEL_NAME = "nvidia/nemotron-3.5-lightning-30b-a3b"

VISION_BASE_URL = os.getenv("VISION_BASE_URL")
B_url = "http://127.0.0.1:8000"

# Google OAuth configuration
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")

GOOGLE_REDIRECT_URI_LOCAL = os.getenv(
    "GOOGLE_REDIRECT_URI_LOCAL",
    "http://localhost:8000/google/callback",
)
GOOGLE_REDIRECT_URI_PRODUCTION = os.getenv(
    "GOOGLE_REDIRECT_URI_PRODUCTION",
    "https://ai-agents-inky-mu.vercel.app/google/callback",
)


def detect_google_environment():
    explicit_environment = (
        os.getenv("GOOGLE_ENVIRONMENT")
        or os.getenv("APP_ENV")
        or os.getenv("ENVIRONMENT")
        or os.getenv("VERCEL_ENV")
    )
    if explicit_environment:
        normalized = explicit_environment.strip().lower()
        if normalized in {"production", "prod", "preview"}:
            return "production"
        if normalized in {"local", "development", "dev"}:
            return "local"

    if os.getenv("VERCEL") or os.getenv("VERCEL_URL"):
        return "production"

    return "local"


GOOGLE_ENVIRONMENT = detect_google_environment()
GOOGLE_REDIRECT_URI = (
    GOOGLE_REDIRECT_URI_PRODUCTION
    if GOOGLE_ENVIRONMENT == "production"
    else GOOGLE_REDIRECT_URI_LOCAL
)
