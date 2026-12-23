import asyncio
import json
import os
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import uvicorn

import agent.loop as agent_loop
import mcp_client


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_for_port(port: int, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.05)
    raise TimeoutError(f"Server did not start on port {port}")


def _build_demo_fastmcp():
    from mcp.server.fastmcp import Context, FastMCP

    server = FastMCP("demo-test-server")

    @server.tool()
    def add_numbers(a: int, b: int) -> int:
        """Add two integers."""
        return a + b

    @server.tool()
    def read_env_var(name: str) -> str:
        """Return the value of an environment variable."""
        return os.getenv(name, "")

    @server.tool()
    def get_cwd() -> str:
        """Return the server working directory."""
        return os.getcwd()

    @server.tool()
    def get_auth_header(ctx: Context) -> str:
        """Return Authorization header seen by HTTP/SSE server."""
        request = ctx.request_context.request
        if request is None:
            return ""
        return request.headers.get("authorization", "")

    return server


class _BackgroundServer:
    def __init__(self, app, port: int):
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        _wait_for_port(self.server.config.port)
        return self

    def __exit__(self, exc_type, exc, tb):
        self.server.should_exit = True
        self.thread.join(timeout=5)


class MCPClientUnitTests(unittest.TestCase):
    def test_normalize_transport(self):
        self.assertEqual(mcp_client.normalize_transport("http"), "streamable-http")
        self.assertEqual(mcp_client.normalize_transport("STREAMABLE_HTTP"), "streamable-http")
        self.assertEqual(mcp_client.normalize_transport("streamablehttp"), "streamable-http")
        self.assertEqual(mcp_client.normalize_transport("sse"), "sse")
        self.assertEqual(mcp_client.normalize_transport("stdio"), "stdio")
        self.assertEqual(
            mcp_client.normalize_transport(None, server_url="https://example.com/sse"),
            "sse",
        )
        self.assertEqual(
            mcp_client.normalize_transport(None, server_url="https://example.com/mcp"),
            "streamable-http",
        )
        self.assertEqual(mcp_client.normalize_transport(None, command="npx"), "stdio")
        with self.assertRaises(ValueError):
            mcp_client.normalize_transport("ftp")
        with self.assertRaises(ValueError):
            mcp_client.normalize_transport(None)

    def test_build_headers_and_auth_deduplication(self):
        self.assertEqual(
            mcp_client.build_headers(headers={"X-Test": "1"}, auth_token="secret"),
            {"X-Test": "1", "Authorization": "Bearer secret"},
        )
        self.assertEqual(
            mcp_client.build_headers(auth_token="Bearer already-prefixed"),
            {"Authorization": "Bearer already-prefixed"},
        )
        self.assertEqual(
            mcp_client.build_headers(
                headers={"authorization": "Basic abc"},
                auth_token="should-not-override",
            ),
            {"authorization": "Basic abc"},
        )
        self.assertEqual(
            mcp_client.build_headers(headers={"X-Empty": "  ", "X-None": None}),
            {},
        )

    def test_build_stdio_env_preserves_default_environment(self):
        env = mcp_client.build_stdio_env({"CUSTOM_KEY": 123})
        self.assertIsInstance(env, dict)
        self.assertEqual(env["CUSTOM_KEY"], "123")
        self.assertIn("PATH", env)

    def test_connect_mcp_validates_inputs(self):
        async def run():
            with self.assertRaises(ValueError):
                async with mcp_client.connect_mcp(transport="stdio", command=None):
                    pass
            with self.assertRaises(ValueError):
                async with mcp_client.connect_mcp(transport="streamable-http", server_url=None):
                    pass
            with self.assertRaises(ValueError):
                async with mcp_client.connect_mcp(transport="sse", server_url="ftp://example.com"):
                    pass
            with self.assertRaises(ValueError):
                async with mcp_client.connect_mcp(
                    transport="stdio",
                    command=sys.executable,
                    cwd="/definitely-does-not-exist-xyz",
                ):
                    pass

        asyncio.run(run())

    def test_discover_tools_paginates(self):
        tool1 = types.SimpleNamespace(name="t1")
        tool2 = types.SimpleNamespace(name="t2")
        session = MagicMock()
        session.list_tools = AsyncMock(
            side_effect=[
                types.SimpleNamespace(tools=[tool1], nextCursor="page-2"),
                types.SimpleNamespace(tools=[tool2], nextCursor=None),
            ]
        )

        tools = asyncio.run(mcp_client.discover_tools(session))
        self.assertEqual([t.name for t in tools], ["t1", "t2"])
        self.assertEqual(session.list_tools.await_count, 2)

    def test_get_tool_input_schema_supports_v1_and_v2(self):
        t_v1 = types.SimpleNamespace(inputSchema={"properties": {"x": {"type": "string"}}})
        t_v2 = types.SimpleNamespace(input_schema={"type": "object", "properties": {"y": {"type": "number"}}})
        t_empty = types.SimpleNamespace()

        self.assertEqual(
            mcp_client.get_tool_input_schema(t_v1),
            {"type": "object", "properties": {"x": {"type": "string"}}},
        )
        self.assertEqual(
            mcp_client.get_tool_input_schema(t_v2),
            {"type": "object", "properties": {"y": {"type": "number"}}},
        )
        self.assertEqual(
            mcp_client.get_tool_input_schema(t_empty),
            {"type": "object", "properties": {}},
        )

    def test_format_tool_result(self):
        text_res = types.SimpleNamespace(
            content=[types.SimpleNamespace(type="text", text="hello world")],
            structuredContent=None,
            isError=False,
        )
        self.assertEqual(mcp_client.format_tool_result(text_res), "hello world")

        err_res = types.SimpleNamespace(
            content=[types.SimpleNamespace(type="text", text="boom")],
            structuredContent=None,
            isError=True,
        )
        self.assertEqual(mcp_client.format_tool_result(err_res), "Error: boom")

        structured_res = types.SimpleNamespace(
            content=[],
            structuredContent={"ok": True, "count": 2},
            isError=False,
        )
        self.assertEqual(json.loads(mcp_client.format_tool_result(structured_res)), {"ok": True, "count": 2})

    def test_unwrap_exception_group(self):
        group = ExceptionGroup("TaskGroup failed", [ValueError("bad url"), RuntimeError("boom")])
        msg = mcp_client.unwrap_exception(group)
        self.assertIn("ValueError: bad url", msg)
        self.assertIn("RuntimeError: boom", msg)


class ParseMCPConfigTests(unittest.TestCase):
    def test_json_mcp_servers_valid_and_invalid(self):
        msg = json.dumps({
            "mcpServers": {
                "remote": {
                    "url": "https://example.com/mcp",
                    "headers": {"Authorization": "Bearer abc"},
                },
                "sse-srv": {
                    "url": "https://example.com/sse",
                    "headers": None,
                },
                "local": {
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"],
                    "env": {"FOO": "bar"},
                },
                "broken-empty": {},
                "broken-http": {"type": "http"},
            }
        })
        parsed = agent_loop.parse_mcp_config(msg)
        self.assertEqual([s["name"] for s in parsed], ["remote", "sse-srv", "local"])
        self.assertEqual(parsed[0]["transport"], "streamable-http")
        self.assertEqual(parsed[1]["transport"], "sse")
        self.assertEqual(parsed[1]["headers"], {})
        self.assertEqual(parsed[2]["transport"], "stdio")
        self.assertEqual(parsed[2]["env"], {"FOO": "bar"})

    def test_codex_toml_http_headers(self):
        toml_msg = """
[mcp_servers.docs]
url = "https://docs.example.com/mcp"
http_headers = { Authorization = "Bearer tok123" }
"""
        parsed = agent_loop.parse_mcp_config(toml_msg)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["name"], "docs")
        self.assertEqual(parsed[0]["transport"], "streamable-http")
        self.assertEqual(parsed[0]["headers"], {"Authorization": "Bearer tok123"})

    def test_cli_variants(self):
        parsed_http = agent_loop.parse_mcp_config(
            'claude mcp add -t http notion https://mcp.notion.com/mcp -H "Authorization: Bearer x"'
        )
        self.assertEqual(parsed_http[0]["name"], "notion")
        self.assertEqual(parsed_http[0]["transport"], "streamable-http")
        self.assertEqual(parsed_http[0]["headers"], {"Authorization": "Bearer x"})

        parsed_gemini = agent_loop.parse_mcp_config(
            "gemini mcp add weather https://weather.example.com/events"
        )
        self.assertEqual(parsed_gemini[0]["transport"], "sse")

        parsed_stdio = agent_loop.parse_mcp_config(
            "claude mcp add -e API_KEY=123 fs -- npx -y @modelcontextprotocol/server-filesystem /tmp"
        )
        self.assertEqual(parsed_stdio[0]["transport"], "stdio")
        self.assertEqual(parsed_stdio[0]["command"], "npx")
        self.assertEqual(parsed_stdio[0]["env"], {"API_KEY": "123"})

        self.assertIsNone(agent_loop.parse_mcp_config("claude mcp add only-name"))

    def test_sanitize_tool_name(self):
        used = set()
        n1 = agent_loop.sanitize_tool_name("my server!", "a.very.long/" + "x" * 70, used)
        n2 = agent_loop.sanitize_tool_name("my server!", "a.very.long/" + "x" * 70, used)
        self.assertLessEqual(len(n1), 64)
        self.assertLessEqual(len(n2), 64)
        self.assertNotEqual(n1, n2)
        self.assertRegex(n1, r"^[a-zA-Z0-9_-]{1,64}$")
        self.assertRegex(n2, r"^[a-zA-Z0-9_-]{1,64}$")


class MCPTransportIntegrationTests(unittest.TestCase):
    def test_stdio_transport_end_to_end_with_env_and_cwd(self):
        server_code = """
from mcp.server.fastmcp import FastMCP
import os

server = FastMCP("stdio-test")

@server.tool()
def add(a: int, b: int) -> int:
    return a + b

@server.tool()
def info() -> str:
    return f"{os.getenv('TEST_TOKEN', '')}|{os.getcwd()}"

server.run(transport="stdio")
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            script_path = os.path.join(tmpdir, "srv.py")
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(server_code)

            async def run():
                async with mcp_client.connect_mcp(
                    transport="stdio",
                    command=sys.executable,
                    args=[script_path],
                    env={"TEST_TOKEN": "ok-42"},
                    cwd=tmpdir,
                    timeout=15.0,
                ) as session:
                    tools = await mcp_client.discover_tools(session)
                    names = sorted(t.name for t in tools)
                    self.assertEqual(names, ["add", "info"])

                    add_res = await mcp_client.execute_tool(session, "add", {"a": 19, "b": 23})
                    self.assertEqual(mcp_client.format_tool_result(add_res), "42")

                    info_res = await mcp_client.execute_tool(session, "info", {})
                    self.assertEqual(
                        mcp_client.format_tool_result(info_res),
                        f"ok-42|{os.path.realpath(tmpdir)}",
                    )

            asyncio.run(run())

    def test_streamable_http_transport_and_agent_error_isolation(self):
        port = _find_free_port()
        server = _build_demo_fastmcp()
        app = server.streamable_http_app()

        with _BackgroundServer(app, port):
            url = f"http://127.0.0.1:{port}/mcp"

            async def run_direct():
                async with mcp_client.connect_mcp(
                    server_url=url,
                    transport="streamable-http",
                    auth_token="my-secret-token",
                    timeout=10.0,
                ) as session:
                    tools = await mcp_client.discover_tools(session)
                    self.assertIn("add_numbers", [t.name for t in tools])

                    res = await mcp_client.execute_tool(session, "add_numbers", {"a": 5, "b": 7})
                    self.assertEqual(mcp_client.format_tool_result(res), "12")

                    auth_res = await mcp_client.execute_tool(session, "get_auth_header", {})
                    self.assertEqual(
                        mcp_client.format_tool_result(auth_res),
                        "Bearer my-secret-token",
                    )

            asyncio.run(run_direct())

            # Test run_agent skips invalid/unreachable servers and calls the healthy one
            dead_port = _find_free_port()
            mcp_configs = [
                {"name": "broken-stdio", "transport": "stdio", "command": None},
                {"name": "dead-http", "transport": "streamable-http", "server_url": f"http://127.0.0.1:{dead_port}/mcp"},
                {"name": "demo", "transport": "streamable-http", "server_url": url},
            ]

            tool_call = types.SimpleNamespace(
                id="call-1",
                function=types.SimpleNamespace(
                    name="demo__add_numbers",
                    arguments='{"a": 8, "b": 14}',
                ),
            )
            first_msg = MagicMock()
            first_msg.tool_calls = [tool_call]
            first_msg.model_dump.return_value = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "demo__add_numbers", "arguments": '{"a": 8, "b": 14}'},
                    }
                ],
            }
            first_response = types.SimpleNamespace(choices=[types.SimpleNamespace(message=first_msg)])

            second_msg = types.SimpleNamespace(tool_calls=None, content="The sum is 22.")
            second_response = types.SimpleNamespace(choices=[types.SimpleNamespace(message=second_msg)])

            cancel_event = threading.Event()
            ask_mock = AsyncMock(side_effect=[first_response, second_response])

            with (
                patch.object(agent_loop, "get_memory", return_value=[]),
                patch.object(agent_loop, "get_mcp_servers", return_value=mcp_configs),
                patch.object(agent_loop, "ask_agent", ask_mock),
            ):
                answer = asyncio.run(
                    agent_loop.run_agent(
                        [{"role": "user", "content": "Add 8 and 14"}],
                        user_id=1,
                        cancel_event=cancel_event,
                    )
                )

            self.assertEqual(answer, "The sum is 22.")
            self.assertEqual(ask_mock.await_count, 2)
            # Ensure cancel_event was passed on BOTH calls
            self.assertIs(ask_mock.await_args_list[0].kwargs.get("cancel_event"), cancel_event)
            self.assertIs(ask_mock.await_args_list[1].kwargs.get("cancel_event"), cancel_event)
            # Ensure formatted tool result (plain "22", not raw CallToolResult repr) was sent to LLM
            second_messages = ask_mock.await_args_list[1].args[0]
            tool_messages = [m for m in second_messages if m.get("role") == "tool"]
            self.assertEqual(tool_messages[0]["content"], "22")

    def test_sse_transport_end_to_end(self):
        port = _find_free_port()
        server = _build_demo_fastmcp()
        app = server.sse_app()

        with _BackgroundServer(app, port):
            url = f"http://127.0.0.1:{port}/sse"

            async def run():
                async with mcp_client.connect_mcp(
                    server_url=url,
                    transport="sse",
                    auth_token="sse-secret",
                    timeout=10.0,
                ) as session:
                    tools = await mcp_client.discover_tools(session)
                    self.assertIn("add_numbers", [t.name for t in tools])

                    res = await mcp_client.execute_tool(session, "add_numbers", {"a": 11, "b": 31})
                    self.assertEqual(mcp_client.format_tool_result(res), "42")

                    auth_res = await mcp_client.execute_tool(session, "get_auth_header", {})
                    self.assertEqual(
                        mcp_client.format_tool_result(auth_res),
                        "Bearer sse-secret",
                    )

            asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
