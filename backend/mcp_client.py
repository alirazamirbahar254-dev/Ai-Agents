from contextlib import asynccontextmanager
import json
import os
import secrets
import time
from typing import Any, Awaitable, Callable
from urllib.parse import urlencode, urljoin

import anyio
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.auth import OAuthClientProvider, PKCEParameters, TokenStorage
from mcp.client.auth.utils import (
    build_oauth_authorization_server_metadata_discovery_urls,
    build_protected_resource_metadata_discovery_urls,
    create_client_registration_request,
    create_oauth_metadata_request,
    extract_resource_metadata_from_www_auth,
    extract_scope_from_www_auth,
    get_client_metadata_scopes,
    handle_auth_metadata_response,
    handle_protected_resource_response,
    handle_registration_response,
)
from mcp.client.sse import sse_client
from mcp.client.stdio import get_default_environment, stdio_client
from mcp.client.streamable_http import (
    create_mcp_http_client,
    streamable_http_client,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken

DEFAULT_CONNECT_TIMEOUT = 30.0
DEFAULT_SSE_READ_TIMEOUT = 300.0
DEFAULT_API_KEY_HEADER = "X-API-Key"
DEFAULT_OAUTH_TTL_SECONDS = 600.0
_PENDING_OAUTH_FLOWS: dict[str, dict[str, Any]] = {}


class MCPAuthRequiredError(Exception):
    """Raised when an MCP server requires authentication to connect."""

    def __init__(
        self,
        message: str,
        *,
        server_url: str | None = None,
        auth_type: str = "unknown",
        authorization_url: str | None = None,
        state: str | None = None,
        www_authenticate: str | None = None,
        status_code: int | None = None,
    ):
        super().__init__(message)
        self.server_url = server_url
        self.auth_type = auth_type
        self.authorization_url = authorization_url
        self.state = state
        self.www_authenticate = www_authenticate
        self.status_code = status_code


class DictTokenStorage(TokenStorage):
    """In-memory TokenStorage backed by serializable dicts for DB persistence."""

    def __init__(
        self,
        tokens: dict[str, Any] | None = None,
        client_info: dict[str, Any] | None = None,
        on_tokens_updated: Callable[[dict[str, Any]], Any] | None = None,
        on_client_info_updated: Callable[[dict[str, Any]], Any] | None = None,
    ):
        self._tokens = OAuthToken.model_validate(tokens) if isinstance(tokens, dict) and tokens.get("access_token") else None
        self._client_info = (
            OAuthClientInformationFull.model_validate(client_info)
            if isinstance(client_info, dict) and client_info.get("client_id")
            else None
        )
        self._on_tokens_updated = on_tokens_updated
        self._on_client_info_updated = on_client_info_updated

    async def get_tokens(self) -> OAuthToken | None:
        return self._tokens

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self._tokens = tokens
        if self._on_tokens_updated is not None:
            data = tokens.model_dump(mode="json", exclude_none=True)
            result = self._on_tokens_updated(data)
            if hasattr(result, "__await__"):
                await result

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self._client_info

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self._client_info = client_info
        if self._on_client_info_updated is not None:
            data = client_info.model_dump(mode="json", exclude_none=True)
            result = self._on_client_info_updated(data)
            if hasattr(result, "__await__"):
                await result


def normalize_transport(transport: str | None, server_url: str | None = None, command: str | None = None) -> str:
    raw = (transport or "").strip().lower().replace("_", "-")
    if raw in ("stdio",):
        return "stdio"
    if raw in ("sse",):
        return "sse"
    if raw in ("http", "streamable-http", "streamablehttp", "http-stream"):
        return "streamable-http"
    if raw:
        raise ValueError(f"Unsupported MCP transport: {transport}")

    if server_url:
        path = server_url.split("?", 1)[0].split("#", 1)[0].rstrip("/").lower()
        return "sse" if path.endswith("/sse") else "streamable-http"
    if command:
        return "stdio"
    raise ValueError("MCP configuration requires either server_url or command")


def _extract_auth_settings(
    auth: dict | None = None,
    auth_token: str | None = None,
    api_key: str | None = None,
    api_key_header: str | None = None,
) -> tuple[str | None, str | None, str, dict[str, str]]:
    """Resolve auth_token, api_key, api_key_header, and extra headers from auth config."""
    resolved_token = auth_token.strip() if isinstance(auth_token, str) and auth_token.strip() else None
    resolved_api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
    resolved_api_key_header = (
        api_key_header.strip()
        if isinstance(api_key_header, str) and api_key_header.strip()
        else DEFAULT_API_KEY_HEADER
    )
    extra_headers: dict[str, str] = {}

    if isinstance(auth, dict):
        auth_type = str(auth.get("type") or "").strip().lower().replace("-", "_")
        if auth_type == "none":
            return None, None, resolved_api_key_header, {}

        if isinstance(auth.get("headers"), dict):
            extra_headers.update(auth["headers"])

        if auth_type in ("api_key", "apikey"):
            key_val = auth.get("api_key") or auth.get("key") or auth.get("value") or auth.get("token")
            if isinstance(key_val, str) and key_val.strip() and not resolved_api_key:
                resolved_api_key = key_val.strip()
            hdr = auth.get("header") or auth.get("header_name") or auth.get("api_key_header")
            if isinstance(hdr, str) and hdr.strip():
                resolved_api_key_header = hdr.strip()
        elif auth_type in ("bearer", "token", "jwt"):
            tok = auth.get("token") or auth.get("bearer_token") or auth.get("value") or auth.get("access_token")
            if isinstance(tok, str) and tok.strip() and not resolved_token:
                resolved_token = tok.strip()
        elif auth_type in ("header", "custom_header", "custom"):
            hdr = auth.get("header") or auth.get("header_name") or "Authorization"
            val = auth.get("value") or auth.get("token") or auth.get("key")
            if isinstance(hdr, str) and hdr.strip() and isinstance(val, str) and val.strip():
                extra_headers[hdr.strip()] = val.strip()
        elif auth_type not in ("oauth", "oauth2", "oauth_2_1", ""):
            tok = auth.get("token") or auth.get("value")
            if isinstance(tok, str) and tok.strip() and not resolved_token:
                resolved_token = tok.strip()

    return resolved_token, resolved_api_key, resolved_api_key_header, extra_headers


def build_headers(
    headers: dict | None = None,
    auth_token: str | None = None,
    api_key: str | None = None,
    api_key_header: str | None = None,
    auth: dict | None = None,
) -> dict[str, str]:
    request_headers: dict[str, str] = {}
    resolved_token, resolved_api_key, resolved_api_key_header, auth_headers = _extract_auth_settings(
        auth=auth,
        auth_token=auth_token,
        api_key=api_key,
        api_key_header=api_key_header,
    )

    for source in (auth_headers, headers):
        if isinstance(source, dict):
            for key, value in source.items():
                if key is None or value is None:
                    continue
                clean_key = str(key).strip()
                clean_value = str(value).strip()
                if clean_key and clean_value:
                    request_headers[clean_key] = clean_value

    if resolved_token:
        has_auth = any(k.lower() == "authorization" for k in request_headers)
        if not has_auth:
            if " " in resolved_token:
                request_headers["Authorization"] = resolved_token
            else:
                request_headers["Authorization"] = f"Bearer {resolved_token}"

    if resolved_api_key:
        has_key_header = any(k.lower() == resolved_api_key_header.lower() for k in request_headers)
        if not has_key_header:
            request_headers[resolved_api_key_header] = resolved_api_key

    return request_headers


def redact_server_config(server: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of an MCP server config with secrets masked for LLM/user display."""
    if not isinstance(server, dict):
        return {}

    sensitive_header_tokens = ("authorization", "token", "key", "secret", "cookie", "auth")
    redacted: dict[str, Any] = {}
    for key, value in server.items():
        if key in ("auth_token", "api_key", "bearer_token"):
            redacted[key] = "***" if value else None
        elif key == "headers" and isinstance(value, dict):
            redacted["headers"] = {
                hk: ("***" if any(tok in hk.lower() for tok in sensitive_header_tokens) else hv)
                for hk, hv in value.items()
            }
        elif key == "env" and isinstance(value, dict):
            redacted["env"] = {ek: "***" for ek in value}
        elif key == "auth" and isinstance(value, dict):
            safe_auth = {}
            for ak, av in value.items():
                if ak in ("token", "key", "api_key", "bearer_token", "value", "client_secret", "access_token", "refresh_token"):
                    safe_auth[ak] = "***" if av else None
                else:
                    safe_auth[ak] = av
            redacted["auth"] = safe_auth
        elif key == "oauth_tokens":
            redacted["oauth_connected"] = bool(isinstance(value, dict) and value.get("access_token"))
        elif key == "oauth_client_info" and isinstance(value, dict):
            redacted["oauth_client_info"] = {
                ck: ("***" if ck == "client_secret" else cv)
                for ck, cv in value.items()
            }
        else:
            redacted[key] = value

    return redacted


def build_stdio_env(env: dict | None = None) -> dict[str, str] | None:
    if not env:
        return None
    if not isinstance(env, dict):
        raise ValueError("STDIO env must be a dictionary")

    merged = dict(get_default_environment())
    for key, value in env.items():
        if key is None or value is None:
            continue
        merged[str(key)] = str(value)
    return merged


def _create_timeout_for_client(timeout: float, sse_read_timeout: float):
    """Create a Timeout object matching whichever httpx package mcp uses."""
    import httpx
    try:
        import mcp.client.streamable_http as sh_module
        if "httpx2" in getattr(sh_module, "__dict__", {}):
            import httpx2
            return httpx2.Timeout(timeout, read=sse_read_timeout)
    except Exception:
        pass
    return httpx.Timeout(timeout, read=sse_read_timeout)


def _validate_http_url(server_url: str | None) -> str:
    if not server_url or not isinstance(server_url, str):
        raise ValueError("MCP server_url is required for HTTP/SSE transport")
    cleaned = server_url.strip()
    if not cleaned.startswith(("http://", "https://")):
        raise ValueError(f"MCP server_url must start with http:// or https://: {cleaned}")
    return cleaned


def _cleanup_expired_oauth_flows() -> None:
    now = time.monotonic()
    expired = [
        state
        for state, data in _PENDING_OAUTH_FLOWS.items()
        if now - data.get("created_at", 0.0) > DEFAULT_OAUTH_TTL_SECONDS
    ]
    for state in expired:
        _PENDING_OAUTH_FLOWS.pop(state, None)


def store_pending_oauth_flow(state: str, data: dict[str, Any]) -> None:
    _cleanup_expired_oauth_flows()
    _PENDING_OAUTH_FLOWS[state] = {**data, "created_at": time.monotonic()}


def pop_pending_oauth_flow(state: str) -> dict[str, Any] | None:
    _cleanup_expired_oauth_flows()
    return _PENDING_OAUTH_FLOWS.pop(state, None)


def get_default_oauth_redirect_uri() -> str:
    explicit = os.getenv("MCP_OAUTH_REDIRECT_URI")
    if explicit and explicit.strip():
        return explicit.strip()
    try:
        from config import B_url, GOOGLE_ENVIRONMENT
        if GOOGLE_ENVIRONMENT == "production":
            base = os.getenv("BACKEND_URL") or os.getenv("FRONTEND_URL") or B_url
        else:
            base = B_url
    except Exception:
        base = "http://127.0.0.1:8000"
    return f"{base.rstrip('/')}/mcp/oauth/callback"


def create_oauth_provider(
    server_url: str,
    redirect_uri: str | None = None,
    *,
    scope: str | None = None,
    client_name: str = "AI Agent MCP Client",
    oauth_tokens: dict[str, Any] | None = None,
    oauth_client_info: dict[str, Any] | None = None,
    oauth_redirect_handler: Callable[[str], Awaitable[None]] | None = None,
    oauth_callback_handler: Callable[[], Awaitable[tuple[str, str | None]]] | None = None,
    on_tokens_updated: Callable[[dict[str, Any]], Any] | None = None,
    on_client_info_updated: Callable[[dict[str, Any]], Any] | None = None,
    timeout: float = 300.0,
) -> OAuthClientProvider:
    effective_redirect = redirect_uri or get_default_oauth_redirect_uri()
    metadata = OAuthClientMetadata(
        client_name=client_name,
        redirect_uris=[effective_redirect],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        scope=scope or None,
    )
    storage = DictTokenStorage(
        tokens=oauth_tokens,
        client_info=oauth_client_info,
        on_tokens_updated=on_tokens_updated,
        on_client_info_updated=on_client_info_updated,
    )
    return OAuthClientProvider(
        server_url=server_url,
        client_metadata=metadata,
        storage=storage,
        redirect_handler=oauth_redirect_handler,
        callback_handler=oauth_callback_handler,
        timeout=timeout,
    )


async def initiate_oauth_flow(
    server_url: str,
    *,
    redirect_uri: str | None = None,
    www_authenticate: str | None = None,
    client_info: dict[str, Any] | None = None,
    scope: str | None = None,
    client_name: str = "AI Agent MCP Client",
    timeout: float = DEFAULT_CONNECT_TIMEOUT,
) -> dict[str, Any] | None:
    """Discover OAuth 2.1 metadata, register client if needed, and build a PKCE authorization URL."""
    effective_redirect = redirect_uri or get_default_oauth_redirect_uri()

    fake_response = httpx.Response(
        401,
        headers={"WWW-Authenticate": www_authenticate} if www_authenticate else {},
    )
    www_auth_resource_meta = extract_resource_metadata_from_www_auth(fake_response)
    www_auth_scope = extract_scope_from_www_auth(fake_response)

    prm = None
    auth_server_url = None
    oauth_metadata = None

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        for url in build_protected_resource_metadata_discovery_urls(www_auth_resource_meta, server_url):
            try:
                resp = await client.send(create_oauth_metadata_request(url))
                prm = await handle_protected_resource_response(resp)
                if prm and prm.authorization_servers:
                    auth_server_url = str(prm.authorization_servers[0])
                    break
            except Exception:
                continue

        for url in build_oauth_authorization_server_metadata_discovery_urls(auth_server_url, server_url):
            try:
                resp = await client.send(create_oauth_metadata_request(url))
                ok, asm = await handle_auth_metadata_response(resp)
                if not ok:
                    break
                if asm:
                    oauth_metadata = asm
                    break
            except Exception:
                continue

        if oauth_metadata is None and prm is None:
            return None

        resolved_scope = scope or get_client_metadata_scopes(www_auth_scope, prm, oauth_metadata)
        metadata = OAuthClientMetadata(
            client_name=client_name,
            redirect_uris=[effective_redirect],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            scope=resolved_scope or None,
        )

        client_info_obj = None
        if isinstance(client_info, dict) and client_info.get("client_id"):
            merged_info = {
                "redirect_uris": [effective_redirect],
                **client_info,
            }
            client_info_obj = OAuthClientInformationFull.model_validate(merged_info)
        else:
            auth_base_url = auth_server_url or server_url
            reg_request = create_client_registration_request(oauth_metadata, metadata, auth_base_url)
            reg_resp = await client.send(reg_request)
            client_info_obj = await handle_registration_response(reg_resp)

    auth_base_url = auth_server_url or server_url
    auth_endpoint = (
        str(oauth_metadata.authorization_endpoint)
        if oauth_metadata and oauth_metadata.authorization_endpoint
        else urljoin(auth_base_url, "/authorize")
    )
    token_endpoint = (
        str(oauth_metadata.token_endpoint)
        if oauth_metadata and oauth_metadata.token_endpoint
        else urljoin(auth_base_url, "/token")
    )

    pkce = PKCEParameters.generate()
    state = secrets.token_urlsafe(32)
    params = {
        "response_type": "code",
        "client_id": client_info_obj.client_id,
        "redirect_uri": effective_redirect,
        "state": state,
        "code_challenge": pkce.code_challenge,
        "code_challenge_method": "S256",
    }
    if resolved_scope:
        params["scope"] = resolved_scope
    if prm and prm.resource:
        params["resource"] = str(prm.resource)

    return {
        "authorization_url": f"{auth_endpoint}?{urlencode(params)}",
        "state": state,
        "code_verifier": pkce.code_verifier,
        "redirect_uri": effective_redirect,
        "token_endpoint": token_endpoint,
        "resource": str(prm.resource) if prm and prm.resource else None,
        "scope": resolved_scope,
        "client_info": client_info_obj.model_dump(mode="json", exclude_none=True),
    }


async def exchange_oauth_code(
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
    token_endpoint: str,
    client_info: dict[str, Any],
    resource: str | None = None,
    timeout: float = DEFAULT_CONNECT_TIMEOUT,
) -> dict[str, Any]:
    """Exchange an OAuth 2.1 authorization code + PKCE verifier for tokens."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
        "client_id": client_info["client_id"],
    }
    if resource:
        data["resource"] = resource

    headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    client_secret = client_info.get("client_secret")
    auth_method = client_info.get("token_endpoint_auth_method") or (
        "client_secret_post" if client_secret else "none"
    )
    http_auth = None
    if client_secret:
        if auth_method == "client_secret_basic":
            http_auth = httpx.BasicAuth(client_info["client_id"], client_secret)
        else:
            data["client_secret"] = client_secret

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(token_endpoint, data=data, headers=headers, auth=http_auth)
        resp.raise_for_status()
        tokens = OAuthToken.model_validate(resp.json())
        return tokens.model_dump(mode="json", exclude_none=True)


def _find_http_status_error(exc: BaseException) -> httpx.HTTPStatusError | None:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        for sub in exc.exceptions:
            found = _find_http_status_error(sub)
            if found is not None:
                return found
    cause = getattr(exc, "__cause__", None) or getattr(exc, "__context__", None)
    if cause is not None and cause is not exc:
        return _find_http_status_error(cause)
    return None


def _raise_if_auth_error(exc: BaseException, server_url: str) -> None:
    if isinstance(exc, MCPAuthRequiredError):
        raise exc
    http_err = _find_http_status_error(exc)
    if http_err is not None and http_err.response.status_code in (401, 403):
        www_auth = http_err.response.headers.get("www-authenticate") or ""
        auth_type = "oauth" if ("resource_metadata" in www_auth.lower() or "bearer" in www_auth.lower()) else "unknown"
        raise MCPAuthRequiredError(
            f"MCP server at {server_url} returned HTTP {http_err.response.status_code} ({www_auth or 'authentication required'})",
            server_url=server_url,
            auth_type=auth_type,
            www_authenticate=www_auth or None,
            status_code=http_err.response.status_code,
        ) from exc


def unwrap_exception(exc: BaseException) -> str:
    if isinstance(exc, BaseExceptionGroup):
        parts = [unwrap_exception(sub) for sub in exc.exceptions]
        unique = list(dict.fromkeys(p for p in parts if p))
        return "; ".join(unique) if unique else str(exc)
    return f"{type(exc).__name__}: {exc}"


@asynccontextmanager
async def connect_mcp(
    server_url: str | None = None,
    auth_token: str | None = None,
    transport: str | None = None,
    headers: dict | None = None,
    command: str | None = None,
    args: list | None = None,
    env: dict | None = None,
    cwd: str | None = None,
    api_key: str | None = None,
    api_key_header: str | None = None,
    auth: dict | None = None,
    oauth_tokens: dict[str, Any] | None = None,
    oauth_client_info: dict[str, Any] | None = None,
    oauth_redirect_uri: str | None = None,
    oauth_scope: str | None = None,
    oauth_redirect_handler: Callable[[str], Awaitable[None]] | None = None,
    oauth_callback_handler: Callable[[], Awaitable[tuple[str, str | None]]] | None = None,
    on_tokens_updated: Callable[[dict[str, Any]], Any] | None = None,
    on_client_info_updated: Callable[[dict[str, Any]], Any] | None = None,
    timeout: float = DEFAULT_CONNECT_TIMEOUT,
    sse_read_timeout: float = DEFAULT_SSE_READ_TIMEOUT,
):
    resolved_transport = normalize_transport(transport, server_url=server_url, command=command)
    request_headers = build_headers(
        headers=headers,
        auth_token=auth_token,
        api_key=api_key,
        api_key_header=api_key_header,
        auth=auth,
    )

    # STDIO
    if resolved_transport == "stdio":
        if not command or not isinstance(command, str) or not command.strip():
            raise ValueError("STDIO command is required")

        safe_args = [str(a) for a in args] if isinstance(args, list) else []
        safe_cwd = cwd.strip() if isinstance(cwd, str) and cwd.strip() else None
        if safe_cwd and not os.path.isdir(safe_cwd):
            raise ValueError(f"STDIO working directory does not exist: {safe_cwd}")

        server_params = StdioServerParameters(
            command=command.strip(),
            args=safe_args,
            env=build_stdio_env(env),
            cwd=safe_cwd,
        )

        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                with anyio.fail_after(timeout):
                    await session.initialize()
                yield session

    # SSE / Streamable HTTP
    else:
        url = _validate_http_url(server_url)
        has_explicit_auth = any(k.lower() == "authorization" for k in request_headers)
        use_oauth = (
            not has_explicit_auth
            and (
                (isinstance(oauth_tokens, dict) and bool(oauth_tokens.get("access_token")))
                or (oauth_redirect_handler is not None and oauth_callback_handler is not None)
            )
        )
        oauth_auth = None
        if use_oauth:
            effective_scope = oauth_scope
            if not effective_scope and isinstance(auth, dict):
                effective_scope = auth.get("scope")
            oauth_auth = create_oauth_provider(
                url,
                redirect_uri=oauth_redirect_uri,
                scope=effective_scope,
                oauth_tokens=oauth_tokens,
                oauth_client_info=oauth_client_info,
                oauth_redirect_handler=oauth_redirect_handler,
                oauth_callback_handler=oauth_callback_handler,
                on_tokens_updated=on_tokens_updated,
                on_client_info_updated=on_client_info_updated,
                timeout=max(timeout, 300.0) if oauth_callback_handler else timeout,
            )

        if resolved_transport == "sse":
            try:
                async with sse_client(
                    url,
                    headers=request_headers or None,
                    timeout=timeout,
                    sse_read_timeout=sse_read_timeout,
                    auth=oauth_auth,
                ) as (read, write):
                    async with ClientSession(read, write) as session:
                        with anyio.fail_after(timeout):
                            await session.initialize()
                        yield session
            except BaseException as exc:
                if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                    raise
                _raise_if_auth_error(exc, url)
                raise
        else:
            http_timeout = _create_timeout_for_client(timeout, sse_read_timeout)
            try:
                async with create_mcp_http_client(
                    headers=request_headers or None,
                    timeout=http_timeout,
                    auth=oauth_auth,
                ) as http_client:
                    async with streamable_http_client(
                        url,
                        http_client=http_client,
                    ) as streams:
                        read, write = streams[0], streams[1]
                        async with ClientSession(read, write) as session:
                            with anyio.fail_after(timeout):
                                await session.initialize()
                            yield session
            except BaseException as exc:
                if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                    raise
                _raise_if_auth_error(exc, url)
                raise


async def discover_tools(session: ClientSession) -> list[Any]:
    tools: list[Any] = []
    cursor = None
    seen_cursors: set[str] = set()

    while True:
        if cursor is None:
            result = await session.list_tools()
        else:
            try:
                result = await session.list_tools(cursor=cursor)
            except TypeError:
                from mcp import types
                result = await session.list_tools(params=types.PaginatedRequestParams(cursor=cursor))

        tools.extend(getattr(result, "tools", None) or [])
        next_cursor = getattr(result, "nextCursor", None) or getattr(result, "next_cursor", None)
        if not next_cursor or next_cursor in seen_cursors:
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor

    return tools


def get_tool_input_schema(tool: Any) -> dict[str, Any]:
    raw_schema = getattr(tool, "inputSchema", None)
    if raw_schema is None:
        raw_schema = getattr(tool, "input_schema", None)

    schema = dict(raw_schema) if isinstance(raw_schema, dict) else {}
    if "type" not in schema:
        schema["type"] = "object"
    if schema.get("type") == "object" and "properties" not in schema:
        schema["properties"] = {}
    return schema


async def execute_tool(session: ClientSession, tool_name: str, arguments: dict | None = None):
    return await session.call_tool(
        tool_name,
        arguments=arguments if isinstance(arguments, dict) else {},
    )


def format_tool_result(result: Any) -> str:
    if result is None:
        return ""

    parts: list[str] = []
    content = getattr(result, "content", None) or []
    for item in content:
        text = getattr(item, "text", None)
        if text is not None:
            parts.append(str(text))
            continue
        resource = getattr(item, "resource", None)
        if resource is not None:
            res_text = getattr(resource, "text", None)
            if res_text is not None:
                parts.append(str(res_text))
                continue
            res_uri = getattr(resource, "uri", None)
            if res_uri is not None:
                parts.append(f"[resource: {res_uri}]")
                continue
        item_type = getattr(item, "type", None)
        if item_type:
            parts.append(f"[{item_type} content]")
        else:
            parts.append(str(item))

    structured = getattr(result, "structuredContent", None)
    if structured is None:
        structured = getattr(result, "structured_content", None)
    if structured is not None and not parts:
        try:
            parts.append(json.dumps(structured, ensure_ascii=False))
        except TypeError:
            parts.append(str(structured))

    output = "\n".join(parts) if parts else str(result)
    is_error = bool(getattr(result, "isError", False) or getattr(result, "is_error", False))
    if is_error and not output.lower().startswith("error"):
        return f"Error: {output}"
    return output
