from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse
from mcp_client import PENDING_OAUTH
import httpx
import time
from controllers.chat import save_mcp_server, get_mcp_servers
from fastapi.responses import RedirectResponse
import os

router = APIRouter()

@router.get("/mcp/oauth/callback")
async def mcp_oauth_callback(
    code: str = Query(None),
    state: str = Query(None),
    error: str = Query(None),
    error_description: str = Query(None)
):

    if error:
        return HTMLResponse(
            f"OAuth Error: {error_description or error}",
            status_code=400
        )

    if not code or not state:
        return HTMLResponse(
            "Authorization code or state missing.",
            status_code=400
        )

    oauth_data = PENDING_OAUTH.get(state)

    if not oauth_data:
        return HTMLResponse(
            "Invalid or expired OAuth state.",
            status_code=400
        )

    token_data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": oauth_data["redirect_uri"],
        "client_id": oauth_data["client_id"],
        "code_verifier": oauth_data["code_verifier"],
    }

    if oauth_data.get("client_secret"):
        token_data["client_secret"] = oauth_data["client_secret"]

    async with httpx.AsyncClient() as client:
        response = await client.post(
            oauth_data["token_endpoint"],
            data=token_data,
            headers={
    "Content-Type": "application/x-www-form-urlencoded",
    "Accept": "application/json"
    }
        )

    response.raise_for_status()
    tokens = response.json()
    print("TOKEN RESPONSE KEYS:", list(tokens.keys()))
    access_token = tokens.get("access_token")
    refresh_token = tokens.get("refresh_token")

    expires_at = int(time.time()) + int(tokens.get("expires_in", 0))

    server_config = {
        "name": oauth_data["server_name"],
        "server_url": oauth_data["server_url"],
        "transport": oauth_data["transport"],
        "auth": {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": tokens.get("token_type"),
        "expires_at": expires_at,
        "client_id": oauth_data["client_id"],
        "token_endpoint": oauth_data["token_endpoint"],
        }
    }

    save_mcp_server(
        oauth_data["user_id"],
        server_config
    )

    saved_servers = get_mcp_servers(oauth_data["user_id"])

    saved_server = next(
        (s for s in saved_servers if s.get("name") == oauth_data["server_name"]),
        {}
    )

    PENDING_OAUTH.pop(state, None)
    if os.getenv("ENVIRONMENT") == "production":
        frontend_url = os.getenv("PRODUCTION_FRONTEND_URL")
    else:
        frontend_url = os.getenv(
            "LOCAL_FRONTEND_URL",
            "http://localhost:5173"
        )

    return RedirectResponse(
        url=frontend_url,
        status_code=303
    )

