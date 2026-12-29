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
import base64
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
    state
):
    authorization_endpoint = auth_metadata["authorization_endpoint"]

    params = {
        "client_id": client_id,
        "response_type": "code",
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "scope": "tasks:read",
        "redirect_uri": redirect_uri,
        "resource": metadata,
        "state": state,
    }

    query_string = urlencode(params)

    return f"{authorization_endpoint}?{query_string}"


# MCP tool definitions cache
MCP_TOOL_CACHE = {}


async def auth_headers(server_url):
    async with httpx.AsyncClient() as client:
        response = await client.get(server_url)
        return response


async def fetch_matadata(metadata_url):
    async with httpx.AsyncClient() as client:
        response = await client.get(metadata_url)
        response.raise_for_status()
        return response.json()


async def fetch_authorization_metadata(auth_server_url):
    metadata_url = (
        f"{auth_server_url}/.well-known/oauth-authorization-server"
    )

    async with httpx.AsyncClient() as client:
        response = await client.get(metadata_url)
        response.raise_for_status()
        return response.json()


async def dynamic_client_registration(auth_authorization_metadata):

    if os.getenv("ENVIRONMENT") == "production":
        redirect_uri = (
            "https://your-backend-domain.com/mcp/oauth/callback"
        )
    else:
        redirect_uri = (
            "http://localhost:8000/mcp/oauth/callback"
        )

    DCR = auth_authorization_metadata["registration_endpoint"]

    client_data = {
        "client_name": "AI Agent",
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none"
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
        print(metadata)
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

        response = await auth_headers(server_url)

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
                    "redirect_uri": redirect_uri,
                    "token_endpoint": auth_metadata["token_endpoint"],
                }

                authorization_url = generate_authorization_url(
                    auth_metadata,
                    client_id,
                    redirect_uri,
                    code_challenge,
                    metadata["resource"],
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