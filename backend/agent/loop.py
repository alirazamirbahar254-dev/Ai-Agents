# Manages the agent loop, executes requested tools, and returns results to the LLM.

from agent.llm import ask_agent, analyze_image
from agent.prompts import system_prompte
from controllers.memory import get_memory
from tools import TOOLS, TOOL_DEFINITIONS
from controllers.chat import save_mcp_server, get_mcp_servers
from mcp_client import connect_mcp, discover_tools, execute_tool
from contextlib import AsyncExitStack
import traceback,json,re,shlex,tomllib 
from urllib.parse import urlparse

def parse_mcp_config(user_message: str):
    text = user_message.strip()

    def normalize(name, server, client=""):
        transport = (
            server.get("transport")
            or server.get("type")
            or server.get("protocol")
            or server.get("connectionType")
            or ""
        ).lower().replace("_", "-")

        if transport in ("stdio",):
            transport = "stdio"
        elif transport in ("sse",):
            transport = "sse"
        elif transport in ("http", "streamable-http"):
            transport = "streamable-http"
        elif server.get("httpUrl"):
            transport = "streamable-http"
        elif server.get("serverUrl"):
            transport = "streamable-http"
        elif server.get("url"):
            transport = "sse" if client == "gemini" else "streamable-http"
        else:
            transport = "stdio"

        return {
            "name": name,
            "server_url": next(
                (
                    server.get(key)
                    for key in (
                        "server_url",
                        "serverUrl",
                        "url",
                        "httpUrl",
                        "http_url",
                        "endpoint",
                        "uri"
                    )
                    if server.get(key)
                ),
                None
            ),

            "transport": transport,
            "headers": server.get("headers", {}),
            "auth_token": server.get("auth_token"),
            "command": server.get("command"),
            "args": server.get("args", []),
            "env": server.get("env", {}),
            "cwd": server.get("cwd")
        }
    # 1. JSON configuration
    try:
        decoder = json.JSONDecoder()

        for match in re.finditer(r"\{", text):
            try:
                config, _ = decoder.raw_decode(text[match.start():])
                servers = config.get("mcpServers") or config.get("servers")

                if servers:
                    return [
                        normalize(name, server)
                        for name, server in servers.items()
                    ]

            except (json.JSONDecodeError, AttributeError):
                continue

    except Exception:
        pass
    
   # 2. TOML configuration (Codex)
    try:
        config = tomllib.loads(text)
        servers = config.get("mcp_servers")

        if servers:
            return [
                normalize(name, server, "codex")
                for name, server in servers.items()
            ]

    except (tomllib.TOMLDecodeError, AttributeError):
        pass

    # 3. CLI commands
    try:
        args = shlex.split(text)
    except ValueError:
        return None

    if len(args) < 3 or args[1:3] != ["mcp", "add"]:
        return None

    client = args[0].lower()

    if client not in ("claude", "gemini", "codex"):
        return None

    name = None
    server_url = None
    transport = None
    headers = {}
    env = {}
    command = None
    command_args = []

    i = 3

    while i < len(args):
        arg = args[i]

        if arg == "--":
            command_args = args[i + 1:]
            if command_args:
                command = command_args.pop(0)
            transport = "stdio"
            break

        elif arg == "--transport" and i + 1 < len(args):
            transport = args[i + 1]
            i += 2

        elif arg == "--url" and i + 1 < len(args):
            server_url = args[i + 1]
            i += 2

        elif arg == "--header" and i + 1 < len(args):
            header = args[i + 1]
            if ":" in header:
                key, value = header.split(":", 1)
                headers[key.strip()] = value.strip()
            i += 2

        elif arg in ("--env", "-e") and i + 1 < len(args):
            value = args[i + 1]
            if "=" in value:
                key, val = value.split("=", 1)
                env[key] = val
            i += 2

        elif arg.startswith("-"):
            i += 1

        else:
            if name is None:
                name = arg
            elif server_url is None and arg.startswith(("http://", "https://")):
                server_url = arg
            elif command is None:
                command = arg
            else:
                command_args.append(arg)
            i += 1

    if not name:
        return None

    if transport == "http":
        transport = "streamable-http"

    if not transport:
        transport = "streamable-http" if server_url else "stdio"

    return [{
    "name": name,
    "server_url": server_url,
    "transport": transport,
    "headers": headers,
    "command": command,
    "args": command_args,
    "env": env,
    "cwd": None
            }]

async def run_agent(
    chat_history,
    user_id,
    cancel_event,
    image_data=None,
    token=None,
    mcp_server_url=None,
    mcp_auth_token=None
):
    
    long_term_memory = get_memory(user_id)
    user_message = chat_history[-1]["content"]
    mcp_config = parse_mcp_config(user_message)

    if mcp_config:
        save_mcp_server(user_id, mcp_config)

    mcp_configs= get_mcp_servers(user_id)

    messages = system_prompte(long_term_memory) + chat_history

    # Image analysis
    image_description = None

    if image_data:
        image_description = await analyze_image(
            image_data,
            question=chat_history[-1]["content"]
        )

        messages.append({
            "role": "system",
            "content": f"Uploaded image analysis: {image_description}"
        })

        if not image_description or "temporarily unavailable" in image_description:
            return "I couldn't analyze the uploaded image. Please try again."

            # MCP connection
    if mcp_configs:
        async with AsyncExitStack() as stack:
            all_tool_definitions = list(TOOL_DEFINITIONS)
            mcp_tool_routes = {}

            for server_config in mcp_configs:
                try :
                    
                    print("SERVER:", server_config["name"])
                    print("TOKEN EXISTS:", bool(server_config.get("auth_token")))
                    print("AUTH HEADER EXISTS:", bool(server_config.get("headers", {}).get("Authorization")))
                    session = await stack.enter_async_context(
                    
                        connect_mcp(
                            server_url=server_config.get("server_url"),
                            auth_token=server_config.get("auth_token"),
                            transport=server_config.get("transport", "streamable-http"),
                            headers=server_config.get("headers"),
                            command=server_config.get("command"),
                            args=server_config.get("args"),
                            env=server_config.get("env")
                        )
                    )
                
                    discovered_tools = await discover_tools(session)
                    for tool in discovered_tools:
                        exposed_name = f"{server_config['name']}__{tool.name}"

                        mcp_tool_routes[exposed_name] = {
                            "session": session,
                            "tool_name": tool.name
                        }

                        all_tool_definitions.append({
                            "type": "function",
                            "function": {
                                "name": exposed_name,
                                "description": tool.description or "",
                                "parameters": tool.inputSchema
                            }
                        })

                except Exception as e:
                    print(f"MCP server connection failed: {e}")
                    traceback.print_exc()
                    continue   

            response = await ask_agent(
                messages,
                tools=all_tool_definitions,
                cancel_event=cancel_event
            )

            while response.choices[0].message.tool_calls:
                if cancel_event.is_set():
                    return None

                messages.append(response.choices[0].message.model_dump())
                chat_history.append(response.choices[0].message.model_dump())

                for tool_call in response.choices[0].message.tool_calls:
                    tool_name = tool_call.function.name
                    args = json.loads(tool_call.function.arguments)
                    print("MCP TOOL CALL:", tool_name, "ARGS:", args)

                    if tool_name in [
                        "create_event", "read_events",
                        "update_events", "delete_events"
                    ]:
                        args["user_id"] = user_id

                    if tool_name in mcp_tool_routes:
                        route = mcp_tool_routes[tool_name]

                        result = await execute_tool(
                            route["session"],
                            route["tool_name"],
                            args
                        )
                    else:
                        result = TOOLS[tool_name]["function"](**args)

                    chat_history.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": str(result)
                    })

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": str(result)
                    })

                response = await ask_agent(
                    messages,
                    tools=all_tool_definitions
                )

    else:
        response = await ask_agent(
            messages,
            tools=TOOL_DEFINITIONS,
            cancel_event=cancel_event
        )

        while response.choices[0].message.tool_calls:

            if cancel_event.is_set():
                return None

            messages.append(response.choices[0].message.model_dump())
            chat_history.append(response.choices[0].message.model_dump())

            for tool_call in response.choices[0].message.tool_calls:
                tool_name = tool_call.function.name
                args = json.loads(tool_call.function.arguments)

                print(f"{tool_name} tool executed!")
                print("Tool arguments:", args)

                if tool_name in ["create_event", "read_events", "update_events", "delete_events"]:
                    args["user_id"] = user_id

                result = TOOLS[tool_name]["function"](**args)

                chat_history.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": str(result)
                })

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": str(result)
                })

            response = await ask_agent(
                messages,
                tools=TOOL_DEFINITIONS
            )

    chat_history.append({
        "role": "assistant",
        "content": response.choices[0].message.content
    })

    return response.choices[0].message.content