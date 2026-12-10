from fastapi import APIRouter, HTTPException, Depends, Request, Response
from auth import create_access_token, get_current_user, verify_token
router = APIRouter()
from fastapi.responses import JSONResponse, RedirectResponse
import os
from .google_oauth import google_login, google_callback
from .google_db import save_google_tokens
import logging

logger = logging.getLogger(__name__)

# Google permission approvel lene keleie 
@router.get("/google/login")
def login(current_user: dict = Depends(get_current_user)):
    user_id = current_user["user_id"]
    authorization_url, state = google_login() #state → OAuth security verification.
    oauth_token = create_access_token({
    "user_id": user_id,
    "oauth_state": state
    })
    
    response = JSONResponse({"authorization_url": authorization_url})
    from config import GOOGLE_ENVIRONMENT
    cookie_secure = (
        os.getenv("COOKIE_SECURE", "true" if GOOGLE_ENVIRONMENT == "production" else "false").lower() == "true"
    )
    response.set_cookie(
        key="oauth_state",
        value=state,
        httponly=True,
        secure=cookie_secure,
        samesite="lax",
        max_age=600
    )
    response.set_cookie(
    key="oauth_user",
    value=oauth_token,
    httponly=True,
    secure=cookie_secure,
    samesite="lax",
    max_age=600
)
    return response
@router.get("/google/status")
def status(current_user: dict = Depends(get_current_user)):
    from .google_db import is_google_connected
    from config import GOOGLE_ENVIRONMENT, GOOGLE_REDIRECT_URI
    return {
        "connected": is_google_connected(current_user["user_id"]),
        "oauth_environment": GOOGLE_ENVIRONMENT,
        "redirect_uri": GOOGLE_REDIRECT_URI,
    }


# Google permission approve hone ke baad user ko hamare backend par wapas bhejta hai.
@router.get("/google/callback")

def callback(
    
    code: str,
    state: str,
    request: Request,
    response: Response
):
    
    saved_state = request.cookies.get("oauth_state")
    oauth_user = request.cookies.get("oauth_user")

    if not saved_state or saved_state != state:
        raise HTTPException(status_code=400, detail="Invalid state token")
    payload = verify_token(oauth_user)

    if not payload or payload.get("oauth_state") != state:
        raise HTTPException(status_code=400, detail="Invalid OAuth token")

    user_id = payload["user_id"]

    try:
        credentials = google_callback(code, state)
        save_google_tokens(user_id, credentials)
    except Exception as exc:
        logger.exception("Google OAuth callback failed for user_id=%s", user_id)
        raise HTTPException(
            status_code=502,
            detail=f"Google OAuth token exchange or save failed: {type(exc).__name__}",
        ) from exc

    from config import GOOGLE_ENVIRONMENT
    cookie_secure = (
        os.getenv("COOKIE_SECURE", "true" if GOOGLE_ENVIRONMENT == "production" else "false").lower() == "true"
    )
    response.delete_cookie("oauth_state", secure=cookie_secure, samesite="lax")
    response.delete_cookie("oauth_user", secure=cookie_secure, samesite="lax")

    from config import GOOGLE_ENVIRONMENT
    if GOOGLE_ENVIRONMENT == "production":
        frontend_url = os.getenv(
            "FRONTEND_URL",
            "https://ai-agent-wine-nine.vercel.app",
        ).rstrip("/")
    else:
        frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    return RedirectResponse(frontend_url + "/", status_code=302)
