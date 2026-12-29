from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse
from mcp_client import PENDING_OAUTH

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

    return HTMLResponse(
        "Authorization code received successfully!"
    )