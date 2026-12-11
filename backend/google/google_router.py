from fastapi import APIRouter, HTTPException, Depends, Request
from auth import create_access_token, get_current_user, verify_token
router = APIRouter()
from fastapi.responses import JSONResponse, RedirectResponse
import os
from urllib.parse import urlsplit
from oauthlib.oauth2.rfc6749.errors import InvalidGrantError
from .google_oauth import GoogleOAuthPermissionError, google_login, google_callback
from .google_db import save_google_tokens
import logging

logger = logging.getLogger(__name__)


def _oauth_cookie_policy():
    from config import GOOGLE_ENVIRONMENT

    is_production = GOOGLE_ENVIRONMENT == "production"
    return is_production, "none" if is_production else "lax"


def _safe_invalid_grant_reason(exc: InvalidGrantError) -> str:
    description = getattr(exc, "description", None)
    if not isinstance(description, str):
        return "unavailable"

    normalized = " ".join(description.strip().lower().split())
    return {
        "bad request": "bad_request",
        "invalid_grant": "invalid_grant",
        "invalid authorization code": "invalid_authorization_code",
        "authorization code has expired": "authorization_code_expired",
        "code has expired": "authorization_code_expired",
        "code was already redeemed": "authorization_code_replayed",
        "authorization code was already redeemed": "authorization_code_replayed",
        "code has already been redeemed": "authorization_code_replayed",
        "redirect_uri_mismatch": "redirect_uri_mismatch",
        "redirect uri mismatch": "redirect_uri_mismatch",
        "client_id mismatch": "oauth_client_mismatch",
        "unauthorized_client": "unauthorized_client",
    }.get(normalized, "unclassified")


# Google permission approvel lene keleie 
@router.get("/google/login")
def login(request: Request, current_user: dict = Depends(get_current_user)):
    user_id = current_user["user_id"]
    authorization_url, state, code_verifier = google_login() #state → OAuth security verification.
    oauth_token = create_access_token({
    "user_id": user_id,
    "oauth_state": state
    })
    
    response = JSONResponse({"authorization_url": authorization_url})
    from config import GOOGLE_REDIRECT_URI
    cookie_secure, cookie_samesite = _oauth_cookie_policy()
    response.set_cookie(
        key="oauth_state",
        value=state,
        httponly=True,
        secure=cookie_secure,
        samesite=cookie_samesite,
        path="/",
        max_age=600
    )
    response.set_cookie(
    key="oauth_user",
    value=oauth_token,
    httponly=True,
    secure=cookie_secure,
    samesite=cookie_samesite,
    path="/",
    max_age=600
)
    response.set_cookie(
        key="oauth_code_verifier",
        value=code_verifier,
        httponly=True,
        secure=cookie_secure,
        samesite=cookie_samesite,
        path="/",
        max_age=600
    )
    logger.info(
    "Google OAuth cookies issued api_host=%s redirect_host=%s oauth_state_cookie_set=%s "
    "oauth_code_verifier_cookie_set=%s domain=host-only path=/ samesite=%s secure=%s",
        request.url.hostname,
    urlsplit(GOOGLE_REDIRECT_URI).hostname,
        True,
        True,
        cookie_samesite,
        cookie_secure,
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
):
    
    saved_state = request.cookies.get("oauth_state")
    oauth_user = request.cookies.get("oauth_user")
    code_verifier = request.cookies.get("oauth_code_verifier")
    state_cookie_present = saved_state is not None
    state_matches = bool(saved_state and saved_state == state)
    logger.info(
        "Google OAuth callback state check host=%s oauth_state_cookie_present=%s state_matches=%s "
        "oauth_code_verifier_cookie_present=%s",
        request.url.hostname,
        state_cookie_present,
        state_matches,
        code_verifier is not None,
    )

    if not state_matches:
        raise HTTPException(status_code=400, detail="Invalid state token")
    payload = verify_token(oauth_user)

    if not payload or payload.get("oauth_state") != state:
        raise HTTPException(status_code=400, detail="Invalid OAuth token")
    if not code_verifier:
        raise HTTPException(
            status_code=400,
            detail="Google OAuth code verifier is missing; start Google login again.",
        )

    user_id = payload["user_id"]

    try:
        credentials = google_callback(code, state, code_verifier)
    except GoogleOAuthPermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InvalidGrantError as exc:
        logger.warning(
            "Google OAuth token exchange rejected authorization code provider_reason=%s",
            _safe_invalid_grant_reason(exc),
        )
        raise HTTPException(
            status_code=400,
            detail="Google authorization code is invalid, expired, or already used; start Google login again.",
        ) from exc
    except Exception as exc:
        logger.error("Google OAuth token exchange failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail=f"Google OAuth token exchange failed: {type(exc).__name__}",
        ) from exc

    try:
        save_google_tokens(user_id, credentials)
    except Exception as exc:
        logger.error("Google OAuth token persistence failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail=f"Google OAuth token persistence failed: {type(exc).__name__}",
        ) from exc

    from config import GOOGLE_ENVIRONMENT
    cookie_secure, cookie_samesite = _oauth_cookie_policy()
    if GOOGLE_ENVIRONMENT == "production":
        frontend_url = os.getenv(
            "FRONTEND_URL",
            "https://ai-agent-wine-nine.vercel.app",
        ).rstrip("/")
    else:
        frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    redirect_response = RedirectResponse(frontend_url + "/", status_code=302)
    redirect_response.delete_cookie("oauth_state", secure=cookie_secure, samesite=cookie_samesite, path="/")
    redirect_response.delete_cookie("oauth_user", secure=cookie_secure, samesite=cookie_samesite, path="/")
    redirect_response.delete_cookie("oauth_code_verifier", secure=cookie_secure, samesite=cookie_samesite, path="/")
    return redirect_response

