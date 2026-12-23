from contextlib import asynccontextmanager
import json
import os
from typing import Any

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.sse import sse_client
from mcp.client.stdio import get_default_environment, stdio_client
from mcp.client.streamable_http import (
    create_mcp_http_client,
    streamable_http_client,
)

DEFAULT_CONNECT_TIMEOUT = 30.0
DEFAULT_SSE_READ_TIMEOUT = 300.0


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


def build_headers(headers: dict | None = None, auth_token: str | None = None) -> dict[str, str]:
    request_headers: dict[str, str] = {}
    if isinstance(headers, dict):
        for key, value in headers.items():
            if key is None or value is None:
                continue
            clean_key = str(key).strip()
            clean_value = str(value).strip()
            if clean_key and clean_value:
                request_headers[clean_key] = clean_value

    if auth_token and isinstance(auth_token, str):
        token = auth_token.strip()
        if token:
            has_auth = any(k.lower() == "authorization" for k in request_headers)
            if not has_auth:
                if " " in token:
                    request_headers["Authorization"] = token
                else:
                    request_headers["Authorization"] = f"Bearer {token}"

    return request_headers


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
    transport: str | None = "streamable-http",
    headers: dict | None = None,
    command: str | None = None,
    args: list | None = None,
    env: dict | None = None,
    cwd: str | None = None,
    timeout: float = DEFAULT_CONNECT_TIMEOUT,
    sse_read_timeout: float = DEFAULT_SSE_READ_TIMEOUT,
):
    resolved_transport = normalize_transport(transport, server_url=server_url, command=command)
    request_headers = build_headers(headers=headers, auth_token=auth_token)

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

    # SSE
    elif resolved_transport == "sse":
        url = _validate_http_url(server_url)
        async with sse_client(
            url,
            headers=request_headers or None,
            timeout=timeout,
            sse_read_timeout=sse_read_timeout,
        ) as (read, write):
            async with ClientSession(read, write) as session:
                with anyio.fail_after(timeout):
                    await session.initialize()
                yield session

    # Streamable HTTP
    else:
        url = _validate_http_url(server_url)
        http_timeout = _create_timeout_for_client(timeout, sse_read_timeout)
        async with create_mcp_http_client(
            headers=request_headers or None,
            timeout=http_timeout,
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
