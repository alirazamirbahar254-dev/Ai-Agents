from fastapi import APIRouter, HTTPException, Depends, Request
from auth import create_access_token, get_current_user, verify_token
router = APIRouter()
from fastapi.responses import JSONResponse, RedirectResponse
import hashlib
import os
import re
from urllib.parse import parse_qs, urlsplit
from oauthlib.oauth2.rfc6749.errors import InvalidGrantError
from .google_oauth import GoogleOAuthPermissionError, google_login, google_callback
from .google_db import save_google_tokens
import logging

logger = logging.getLogger(__name__)


def _oauth_cookie_policy():
    from config import GOOGLE_ENVIRONMENT

    is_production = GOOGLE_ENVIRONMENT == "production"
    return is_production, "none" if is_production else "lax"


def _oauth_cookie_names(state: str):
    from config import GOOGLE_ENVIRONMENT

    if GOOGLE_ENVIRONMENT != "production":
        return "oauth_state", "oauth_user", "oauth_code_verifier"
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", state):
        raise HTTPException(status_code=400, detail="Invalid OAuth state")

    transaction_id = hashlib.sha256(state.encode("ascii")).hexdigest()
    return (
        f"oauth_state_{transaction_id}",
        f"oauth_user_{transaction_id}",
        f"oauth_code_verifier_{transaction_id}",
    )


def _oauth_state_fingerprint(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()[:12]


def _start_google_login(request: Request, user_id: int, redirect_to_google: bool):
    authorization_url, state, code_verifier = google_login()
    oauth_token = create_access_token({
        "user_id": user_id,
        "oauth_state": state,
    })

    if redirect_to_google:
        response = RedirectResponse(authorization_url, status_code=303)
    else:
        response = JSONResponse({"authorization_url": authorization_url})

    from config import GOOGLE_REDIRECT_URI
    cookie_secure, cookie_samesite = _oauth_cookie_policy()
    state_cookie, user_cookie, verifier_cookie = _oauth_cookie_names(state)
    for key, value in (
        (state_cookie, state),
        (user_cookie, oauth_token),
        (verifier_cookie, code_verifier),
    ):
        response.set_cookie(
            key=key,
            value=value,
            httponly=True,
            secure=cookie_secure,
            samesite=cookie_samesite,
            path="/",
            max_age=600,
        )

    logger.info(
        "Google OAuth cookies issued api_host=%s redirect_host=%s "
        "oauth_state_cookie_set=%s oauth_user_cookie_set=%s "
        "oauth_code_verifier_cookie_set=%s transaction=%s "
        "domain=host-only path=/ samesite=%s secure=%s",
        request.url.hostname,
        urlsplit(GOOGLE_REDIRECT_URI).hostname,
        True,
        True,
        True,
        _oauth_state_fingerprint(state),
        cookie_samesite,
        cookie_secure,
    )
    return response


async def _form_access_token(request: Request) -> str:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/x-www-form-urlencoded":
        raise HTTPException(status_code=415, detail="Expected form-encoded OAuth login")

    try:
        values = parse_qs((await request.body()).decode("utf-8"), strict_parsing=True)
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid OAuth login form") from exc

    tokens = values.get("access_token", [])
    if len(tokens) != 1 or not tokens[0]:
        raise HTTPException(status_code=400, detail="OAuth login token is missing")
    return tokens[0]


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
    return _start_google_login(request, current_user["user_id"], redirect_to_google=False)


@router.post("/google/login")
async def production_login(request: Request):
    from config import GOOGLE_ENVIRONMENT

    if GOOGLE_ENVIRONMENT != "production":
        raise HTTPException(status_code=404, detail="Not found")

    access_token = await _form_access_token(request)
    current_user = verify_token(access_token)
    if not current_user or not current_user.get("user_id"):
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    return _start_google_login(request, current_user["user_id"], redirect_to_google=True)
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
    state_cookie, user_cookie, verifier_cookie = _oauth_cookie_names(state)
    saved_state = request.cookies.get(state_cookie)
    oauth_user = request.cookies.get(user_cookie)
    code_verifier = request.cookies.get(verifier_cookie)
    state_cookie_present = saved_state is not None
    state_matches = bool(saved_state and saved_state == state)
    payload = verify_token(oauth_user) if oauth_user else None
    user_token_matches = bool(payload and payload.get("oauth_state") == state)
    logger.info(
        "Google OAuth callback state check host=%s oauth_state_cookie_present=%s state_matches=%s "
        "oauth_user_cookie_present=%s oauth_user_signature_valid=%s "
        "oauth_user_state_matches=%s oauth_code_verifier_cookie_present=%s transaction=%s",
        request.url.hostname,
        state_cookie_present,
        state_matches,
        oauth_user is not None,
        payload is not None,
        user_token_matches,
        code_verifier is not None,
        _oauth_state_fingerprint(state),
    )

    if not state_matches:
        raise HTTPException(status_code=400, detail="Invalid state token")

    if not user_token_matches:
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
    state_cookie, user_cookie, verifier_cookie = _oauth_cookie_names(state)
    if GOOGLE_ENVIRONMENT == "production":
        frontend_url = os.getenv(
            "FRONTEND_URL",
            "https://ai-agent-wine-nine.vercel.app",
        ).rstrip("/")
    else:
        frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    if GOOGLE_ENVIRONMENT == "production":
        redirect_response = RedirectResponse(frontend_url + "/?calendar_connected=true", status_code=302)
    else:
        redirect_response = RedirectResponse(frontend_url + "/", status_code=302)
    redirect_response.delete_cookie(state_cookie, secure=cookie_secure, samesite=cookie_samesite, path="/")
    redirect_response.delete_cookie(user_cookie, secure=cookie_secure, samesite=cookie_samesite, path="/")
    redirect_response.delete_cookie(verifier_cookie, secure=cookie_secure, samesite=cookie_samesite, path="/")
    return redirect_response

