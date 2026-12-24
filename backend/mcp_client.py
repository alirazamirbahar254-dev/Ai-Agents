from contextlib import asynccontextmanager
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client
from mcp.client.sse import sse_client

@asynccontextmanager
async def connect_mcp(
    server_url: str = None,
    auth_token: str = None,
    transport: str = "streamable-http",
    headers: dict = None,
    command: str = None,
    args: list = None,
    env: dict = None
):
    
    request_headers = dict(headers or {})

    if auth_token:
        request_headers["Authorization"] = f"Bearer {auth_token}"

    # STDIO
    if transport == "stdio":
        if not command:
            raise ValueError("STDIO command is required")

        server_params = StdioServerParameters(
            command=command,
            args=args or [],
            env=env or None
        )

        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session

    # SSE
    elif transport == "sse":
        async with sse_client(
            server_url,
            headers=request_headers
        ) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session

    # Streamable HTTP
    else:
        async with streamablehttp_client(
            server_url,
            headers=request_headers
        ) as (read, write, get_session_id):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session

async def discover_tools(session):
    result = await session.list_tools()
    return result.tools


async def execute_tool(session, tool_name, arguments):
    result = await session.call_tool(
        tool_name,
        arguments=arguments
    )
    return result