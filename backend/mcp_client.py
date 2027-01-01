from contextlib import asynccontextmanager
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client
from mcp.client.sse import sse_client
import asyncio
import re
import httpx
import os
import secrets
import hashlib
import base64,time
from urllib.parse import urlparse, urlencode
PENDING_OAUTH = {}

def generate_pkce():
    code_verifier = secrets.token_urlsafe(64)

    code_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(code_verifier.encode()).digest()
    ).decode().rstrip("=")

    return code_verifier, code_challenge


def generate_authorization_url(
    auth_metadata,
    client_id,
    redirect_uri,
    code_challenge,
    metadata,
    resource_metadata,
    state
):
    
    authorization_endpoint = auth_metadata["authorization_endpoint"]
    
    supported_scopes = list(dict.fromkeys(
    resource_metadata.get("scopes_supported", [])
    + auth_metadata.get("scopes_supported", [])
    ))

    scope_value = " ".join(
        dict.fromkeys(
            scope for scope in supported_scopes
            if isinstance(scope, str) and scope.strip()
        )
    )

    params = {
        "client_id": client_id,
        "response_type": "code",
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "scope": scope_value,
        "redirect_uri": redirect_uri,
        "resource": metadata,
        "state": state,
    }

    query_string = urlencode(params)

    return f"{authorization_endpoint}?{query_string}"

# MCP tool definitions cache
MCP_TOOL_CACHE = {}
def is_token_expired(auth):

    expires_at = auth.get("expires_at")

    if not expires_at:
        return True

    return time.time() >= int(expires_at)
async def refresh_mcp_token(auth, user_id, server_config):
    if not auth.get("refresh_token"):
        raise ValueError("Refresh token missing")

    token_data = {
        "grant_type": "refresh_token",
        "refresh_token": auth["refresh_token"],
        "client_id": auth["client_id"],
    }

    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            auth["token_endpoint"],
            data=token_data,
            headers={
                "Content-Type": "application/x-www-form-urlencoded"
            }
        )

    response.raise_for_status()
    tokens = response.json()

    updated_auth = {
        **auth,
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token") or auth["refresh_token"],
        "token_type": tokens.get("token_type", auth.get("token_type")),
        "expires_at": int(time.time()) + int(tokens.get("expires_in", 0)),
    }

    updated_config = {
        **server_config,
        "auth": updated_auth
    }

    from controllers.chat import save_mcp_server
    save_mcp_server(user_id, updated_config)

    return updated_auth["access_token"]

async def auth_headers(server_url, headers=None):

    async with httpx.AsyncClient() as client:
        response = await client.get(
            server_url,
            headers=headers or {}
        )
        return response


async def fetch_matadata(metadata_url):
    async with httpx.AsyncClient() as client:
        response = await client.get(metadata_url)
        response.raise_for_status()
        return response.json()


async def fetch_authorization_metadata(auth_server_url):
    parsed = urlparse(auth_server_url.rstrip("/"))
    issuer_path = parsed.path.rstrip("/")
    base_url = f"{parsed.scheme}://{parsed.netloc}"

    if issuer_path:
        urls = [
            f"{base_url}/.well-known/oauth-authorization-server{issuer_path}",
            f"{base_url}/.well-known/openid-configuration{issuer_path}",
            f"{auth_server_url.rstrip('/')}/.well-known/openid-configuration",
        ]
    else:
        urls = [
            f"{base_url}/.well-known/oauth-authorization-server",
            f"{base_url}/.well-known/openid-configuration",
        ]

    async with httpx.AsyncClient(timeout=15) as client:
        for url in urls:
            response = await client.get(url)

            if response.status_code == 200:
                return response.json()

            if response.status_code != 404:
                response.raise_for_status()

    raise ValueError("Authorization server metadata not found")

async def dynamic_client_registration(auth_authorization_metadata):

    if os.getenv("ENVIRONMENT") == "production":
        redirect_uri = os.getenv("PRODUCTION_REDIRECT_URI")
    else:
        redirect_uri = os.getenv(
            "LOCAL_REDIRECT_URI",
            "http://localhost:8000/mcp/oauth/callback"
        )

    DCR = auth_authorization_metadata.get("registration_endpoint")

    if not DCR:
        auth_url = auth_authorization_metadata.get(
            "authorization_endpoint", ""    
        )

        if urlparse(auth_url).hostname == "github.com":
            client_id = os.getenv("GITHUB_CLIENT_ID")
            client_secret = os.getenv("GITHUB_CLIENT_SECRET")

            if not client_id or not client_secret:
                raise ValueError("GitHub OAuth credentials missing")

            return {
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri
            }

        raise ValueError(
            "OAuth Dynamic Client Registration is not supported by this server"
        )
    
    client_data = {
        "client_name": "AI Agent",
        "redirect_uris": [redirect_uri],
        "grant_types": [
        "authorization_code",
        "refresh_token"
        ],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        
    }

    async with httpx.AsyncClient() as client:
        response = await client.post(DCR, json=client_data)
        response.raise_for_status()

        return {
            **response.json(),
            "redirect_uri": redirect_uri
        }


async def extract_meta_data(response):

    if response is None:
        return None

    challenge = response.headers.get("WWW-Authenticate")

    if challenge is None:
        return None

    match = re.search(
        r'resource_metadata="([^"]+)"',
        challenge
    )

    if match:
        metadata_url = match.group(1)
        metadata = await fetch_matadata(metadata_url)
        return metadata

    return None


@asynccontextmanager
async def connect_mcp(
    server_url: str = None,
    auth_token: str = None,
    transport: str = "streamable-http",
    headers: dict = None,
    command: str = None,
    args: list = None,
    env: dict = None,
    cwd: str = None,
    timeout: float = 15.0,
    user_id: int = None,
    server_name: str = None,
):

    request_headers = dict(headers or {})

    if auth_token:
        request_headers["Authorization"] = f"Bearer {auth_token}"

    # STDIO connection
    if transport == "stdio":

        if not command:
            raise ValueError("STDIO command is required")

        server_params = StdioServerParameters(
            command=command,
            args=args or [],
            env=env or None,
            cwd=cwd,
        )

        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await asyncio.wait_for(
                    session.initialize(),
                    timeout=timeout
                )
                yield session

    # SSE connection
    elif transport == "sse":

        async with sse_client(
            server_url,
            headers=request_headers,
        ) as (read, write):

            async with ClientSession(read, write) as session:
                await asyncio.wait_for(
                    session.initialize(),
                    timeout=timeout
                )
                yield session

    # Streamable HTTP connection
    else:

        response = await auth_headers(server_url,request_headers)

        if response.status_code == 401:

            metadata = await extract_meta_data(response)

            if metadata:

                auth_server_url = metadata["authorization_servers"][0]

                auth_metadata = await fetch_authorization_metadata(
                    auth_server_url
                )

                client_info = await dynamic_client_registration(
                    auth_metadata
                )

                redirect_uri = client_info["redirect_uri"]
                client_id = client_info["client_id"]

                code_verifier, code_challenge = generate_pkce()
                state = secrets.token_urlsafe(32)
    
                PENDING_OAUTH[state] = {
                    "code_verifier": code_verifier,
                    "client_id": client_id,
                    "client_secret": client_info.get("client_secret"),
                    "redirect_uri": redirect_uri,
                    "token_endpoint": auth_metadata["token_endpoint"],
                    "user_id": user_id,
                    "server_name": server_name,
                    "server_url": server_url,
                    "transport": transport,

                }

                authorization_url = generate_authorization_url(
                    auth_metadata,
                    client_id,
                    redirect_uri,
                    code_challenge,
                    metadata["resource"],
                    metadata,
                    state,
                )

                raise Exception(
                    f"Please authorize: {authorization_url}"
                )

        async with streamablehttp_client(
            server_url,
            headers=request_headers,
        ) as (read, write, get_session_id):

            async with ClientSession(read, write) as session:
                await asyncio.wait_for(
                    session.initialize(),
                    timeout=timeout
                )
                yield session


async def discover_tools(session):
    result = await session.list_tools()
    return result.tools


def get_cached_tools(server_key):
    return MCP_TOOL_CACHE.get(server_key)


def cache_tools(server_key, tools):

    MCP_TOOL_CACHE[server_key] = [
        {
            "name": tool.name,
            "description": tool.description or "",
            "input_schema": get_tool_input_schema(tool),
        }
        for tool in tools
    ]


def remove_cached_tools(server_key):
    MCP_TOOL_CACHE.pop(server_key, None)


async def execute_tool(session, tool_name, arguments):

    result = await session.call_tool(
        tool_name,
        arguments=arguments
    )

    return result


def normalize_transport(
    raw_transport=None,
    server_url=None,
    command=None
):

    transport = (raw_transport or "").lower().strip()

    if transport in ("stdio",):
        return "stdio"

    if transport in ("sse",):
        return "sse"

    if transport in ("streamable-http", "streamable_http", "http"):
        return "streamable-http"

    if command:
        return "stdio"

    return "streamable-http"


def get_tool_input_schema(tool):

    schema = getattr(tool, "inputSchema", None)

    if isinstance(schema, dict):
        return schema

    return {"type": "object", "properties": {}}


def format_tool_result(result):

    if getattr(result, "isError", False):
        prefix = "Error: "
    else:
        prefix = ""

    content = getattr(result, "content", None) or []

    texts = [
        item.text
        for item in content
        if getattr(item, "type", None) == "text"
    ]

    if texts:
        return prefix + "\n".join(texts)

    structured = getattr(result, "structuredContent", None)

    if structured is not None:
        import json
        return prefix + json.dumps(
            structured,
            ensure_ascii=False
        )

    return prefix + "No result"


def unwrap_exception(exc):

    if isinstance(exc, BaseExceptionGroup):
        return "; ".join(
            unwrap_exception(e)
            for e in exc.exceptions
        )

    cause = exc.__cause__ or exc.__context__

    if cause:
        return unwrap_exception(cause)

    return str(exc)


# URL se name and URL alag karta hai
def extract_url(message):

    url_pattern = r'(https?://\S+|www\.\S+)'

    url = re.findall(url_pattern, message)

    if url:
        return url[0]

    return None


# Name se extra cheezein alag karta hai
def extract_server_name(url):

    server_name = urlparse(url).hostname

    if not server_name:
        return None

    parts = server_name.split("-")
    name = "-".join(parts[:2])

    return name


# Name and URL lekar config banata hai
def create_server_config(name, url):

    return {
        "name": name,
        "server_url": url,
        "transport": "streamable-http"
    }