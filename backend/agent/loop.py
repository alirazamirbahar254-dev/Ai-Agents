# Manages the agent loop, executes requested tools, and returns results to the LLM.
from contextlib import AsyncExitStack
import hashlib
import json
import re
import shlex
import tomllib
from agent.llm import analyze_image, ask_agent
from agent.prompts import system_prompte
from controllers.chat import get_mcp_servers, save_mcp_server, remove_mcp_server
from controllers.memory import get_memory
from mcp_client import refresh_mcp_token
from mcp_client import is_token_expired, refresh_mcp_token

from mcp_client import (
    connect_mcp,
    discover_tools,
    execute_tool,
    format_tool_result,
    normalize_transport,
    unwrap_exception,
    get_cached_tools,
    cache_tools,
    extract_url,
    extract_server_name,
    create_server_config,
)

from tools import TOOL_DEFINITIONS, TOOLS

MCP_CONNECT_TIMEOUT = 15.0
MAX_TOOL_NAME_LENGTH = 64

def _normalize_server_entry(name: str, server: dict, client: str = "") -> dict | None:
    if not isinstance(name, str) or not name.strip() or not isinstance(server, dict):
        return None

    server_url = next(
        (
            str(server.get(key)).strip()
            for key in (
                "server_url",
                "serverUrl",
                "url",
                "httpUrl",
                "http_url",
                "endpoint",
                "uri",
            )

            if isinstance(server.get(key), str) and server.get(key).strip()
        ),
        None,
    )

    command = server.get("command")
    command = command.strip() if isinstance(command, str) and command.strip() else None

    raw_transport = (
        server.get("transport")
        or server.get("type")
        or server.get("protocol")
        or server.get("connectionType")
        or ""
    )

    if not raw_transport and server.get("httpUrl"):
        raw_transport = "streamable-http"
    elif not raw_transport and server_url and client == "gemini":
        raw_transport = "sse"

    try:
        transport = normalize_transport(
            raw_transport or None,
            server_url=server_url,
            command=command,
        )

    except ValueError:
        return None

    if transport == "stdio" and not command:
        return None
    if transport in ("sse", "streamable-http"):
        if not server_url or not server_url.startswith(("http://", "https://")):
            return None

    raw_headers = server.get("headers")
    raw_http_headers = server.get("http_headers")
    headers = {}

    if isinstance(raw_headers, dict):
        headers.update(raw_headers)
    if isinstance(raw_http_headers, dict):
        headers.update(raw_http_headers)

    raw_args = server.get("args")
    args = [str(a) for a in raw_args] if isinstance(raw_args, list) else []

    raw_env = server.get("env")
    env = {str(k): str(v) for k, v in raw_env.items() if v is not None} if isinstance(raw_env, dict) else {}

    raw_auth_token = server.get("auth_token")
    auth_token = raw_auth_token.strip() if isinstance(raw_auth_token, str) and raw_auth_token.strip() else None

    raw_cwd = server.get("cwd")
    cwd = raw_cwd.strip() if isinstance(raw_cwd, str) and raw_cwd.strip() else None

    return {
        "name": name.strip(),
        "server_url": server_url if transport != "stdio" else None,
        "transport": transport,
        "headers": headers,
        "auth_token": auth_token,
        "auth": server.get("auth") if isinstance(server.get("auth"), dict) else {},
        "command": command if transport == "stdio" else None,
        "args": args if transport == "stdio" else [],
        "env": env if transport == "stdio" else {},
        "cwd": cwd if transport == "stdio" else None,
    }

def is_valid_mcp_server(server: dict) -> bool:
    if not isinstance(server, dict):
        return False
    return _normalize_server_entry(server.get("name"), server) is not None

def sanitize_tool_name(server_name: str, tool_name: str, used_names: set[str]) -> str:
    raw = f"{server_name}__{tool_name}"
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", raw).strip("_") or "mcp_tool"
    candidate = cleaned[:MAX_TOOL_NAME_LENGTH]

    if candidate not in used_names:
        used_names.add(candidate)
        return candidate

    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    prefix = cleaned[: MAX_TOOL_NAME_LENGTH - len(digest) - 1]
    candidate = f"{prefix}_{digest}"
    used_names.add(candidate)
    return candidate

def get_mcp_cache_key(server_config):
    config = json.dumps(server_config, sort_keys=True)
    return hashlib.sha256(config.encode()).hexdigest()

def parse_mcp_config(user_message: str):
    if not isinstance(user_message, str):
        return None
    text = user_message.strip()
    if not text:
        return None

    # 1. JSON configuration
    try:
        decoder = json.JSONDecoder()
        for match in re.finditer(r"\{", text):
            try:
                config, _ = decoder.raw_decode(text[match.start():])
                if not isinstance(config, dict):
                    continue
                servers = config.get("mcpServers") or config.get("servers")
                if isinstance(servers, dict):
                    parsed = [
                        entry
                        for name, server in servers.items()
                        if (entry := _normalize_server_entry(name, server)) is not None
                    ]
                    
                    if parsed:
                        return parsed
            except (json.JSONDecodeError, AttributeError):
                continue
    except Exception:
        pass

    # 2. TOML configuration (Codex)
    try:
        config = tomllib.loads(text)
        servers = config.get("mcp_servers")
        if isinstance(servers, dict):
            parsed = [
                entry
                for name, server in servers.items()
                if (entry := _normalize_server_entry(name, server, "codex")) is not None
            ]
            if parsed:
                return parsed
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
        elif arg in ("--transport", "-t") and i + 1 < len(args):
            transport = args[i + 1]
            i += 2
        elif arg in ("--url", "-u") and i + 1 < len(args):
            server_url = args[i + 1]
            i += 2
        elif arg in ("--header", "-H") and i + 1 < len(args):
            header = args[i + 1]
            if ":" in header:
                key, value = header.split(":", 1)
                headers[key.strip()] = value.strip()
            i += 2
        elif arg in ("--env", "-e") and i + 1 < len(args):
            value = args[i + 1]
            if "=" in value:
                key, val = value.split("=", 1)
                env[key.strip()] = val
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

    entry = _normalize_server_entry(
        name,
        {
            "server_url": server_url,
            "transport": transport or None,
            "headers": headers,
            "command": command,
            "args": command_args,
            "env": env,
        },

        client=client,
    )
    return [entry] if entry else None

async def _run_tool_loop(messages, chat_history, user_id, cancel_event, tool_definitions, mcp_tool_routes):
    response = await ask_agent(
        messages,
        tools=tool_definitions,
        cancel_event=cancel_event,
    )

    if response is None:
        return None

    while response.choices[0].message.tool_calls:
        if cancel_event and cancel_event.is_set():
            return None

        assistant_msg = {
            "role": "assistant",
            "content": response.choices[0].message.content,
        }

        if response.choices[0].message.tool_calls:
            assistant_msg["tool_calls"] = [
                tool_call.model_dump()
                for tool_call in response.choices[0].message.tool_calls
            ]

        messages.append(assistant_msg)
        chat_history.append(assistant_msg)

        for tool_call in response.choices[0].message.tool_calls:
            tool_name = tool_call.function.name
            raw_args = tool_call.function.arguments or "{}"

            try:
                args = json.loads(raw_args)
                if not isinstance(args, dict):
                    raise ValueError("Tool arguments must be a JSON object")
            except Exception as exc:
                result_text = f"Error: Invalid tool arguments: {exc}"
            else:
                print("TOOL CALL:", tool_name, "ARGS:", args)
                try:
                    if tool_name in mcp_tool_routes:
                        route = mcp_tool_routes[tool_name]

                        config = route["server_config"]
                        auth = config.get("auth") or {}

                        if auth and is_token_expired(auth):
                            auth_token = await refresh_mcp_token(auth, user_id, config)
                        else:
                            auth_token = auth.get("access_token") or config.get("auth_token")
                        


                        async with connect_mcp(
                            server_url=config.get("server_url"),
                            auth_token=auth_token,
                            transport=config.get("transport"),
                            headers=config.get("headers"),
                            command=config.get("command"),
                            args=config.get("args"),
                            env=config.get("env"),
                            cwd=config.get("cwd"),
                            timeout=MCP_CONNECT_TIMEOUT,
                            user_id=user_id,
                            server_name=config.get("name"),
                        ) as session:
                            mcp_result = await execute_tool(
                                session,
                                route["tool_name"],
                                args,
                            )

                           
                        result_text = format_tool_result(mcp_result)
                                        
                    elif tool_name in TOOLS:
                        if tool_name in (
                            "create_event",
                            "read_events",
                            "update_events",
                            "delete_events",
                        ):
                            args["user_id"] = user_id
                        result_text = str(TOOLS[tool_name]["function"](**args))
                    else:
                        result_text = f"Error: Unknown tool '{tool_name}'"
                except BaseException as exc:
                    if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                        raise

                    error_text = unwrap_exception(exc)

                    if "Please authorize:" in error_text:
                        result_text = error_text.replace("Please authorize: ", "", 1)
                    else:
                        result_text = f"Error executing tool '{tool_name}': {error_text}"

            tool_msg = {
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": result_text,
            }
            chat_history.append(tool_msg)
            messages.append(tool_msg)

        response = await ask_agent(
            messages,
            tools=tool_definitions,
            cancel_event=cancel_event,
        )

        if response is None:
            return None

    content = response.choices[0].message.content
    chat_history.append({
        "role": "assistant",
        "content": content,
    })

    return content

async def run_agent(
    chat_history,
    user_id,
    cancel_event,
    image_data=None,
    token=None,
    mcp_server_url=None,
    mcp_auth_token=None,
):
    
    long_term_memory = get_memory(user_id)
    user_message = chat_history[-1]["content"]
   
    disconnect_match = re.match(
        r"^\s*disconnect\s+(?:mcp\s+server\s+)?(.+?)\s*$",
        user_message,
        re.IGNORECASE
    )

    if disconnect_match:
        server_name = disconnect_match.group(1).strip()

        servers = get_mcp_servers(user_id) or []
        server = next(
            (s for s in servers if s["name"].lower() == server_name.lower()),
            None
        )

        if not server:
            return f"MCP server '{server_name}' is not connected."

        normalized = _normalize_server_entry(server["name"], server)

        if normalized:
            cache_key = get_mcp_cache_key(normalized)
            remove_cached_tools(cache_key)

        remove_mcp_server(user_id, server_name)

        return f"MCP server '{server_name}' disconnected successfully."
    server_url = extract_url(user_message)
    name = extract_server_name(server_url)
    server_config = create_server_config(name, server_url)

    if server_url and name:
        mcp_config = [server_config]
    else:
        mcp_config = parse_mcp_config(user_message)

    if mcp_config:
        save_mcp_server(user_id, mcp_config)

        for server_config in mcp_config:
            cache_key = get_mcp_cache_key(server_config)

            try:
                async with connect_mcp(
                    server_url=server_config.get("server_url"),
                    auth_token=server_config.get("auth_token"),
                    transport=server_config.get("transport"),
                    headers=server_config.get("headers"),
                    command=server_config.get("command"),
                    args=server_config.get("args"),
                    env=server_config.get("env"),
                    cwd=server_config.get("cwd"),
                    timeout=MCP_CONNECT_TIMEOUT,
                    user_id=user_id,
                    server_name=server_config.get("name"),
                ) as session:
                    discovered_tools = await discover_tools(session)

                cache_tools(cache_key, discovered_tools)

            except Exception as exc:
                if "Please authorize:" in str(exc):
                    return str(exc).replace("Please authorize: ", "")
                print(f"MCP CONNECTION ERROR: {exc}")
                return f"MCP connection failed: {exc}"

    mcp_configs = get_mcp_servers(user_id) or []

    messages = system_prompte(long_term_memory) + chat_history

    # Image analysis
    if image_data:
        image_description = await analyze_image(
            image_data,
            question=chat_history[-1]["content"],
        )

        messages.append({
            "role": "system",
            "content": f"Uploaded image analysis: {image_description}",
        })

        if not image_description or "temporarily unavailable" in image_description:
            return "I couldn't analyze the uploaded image. Please try again."

    all_tool_definitions = list(TOOL_DEFINITIONS)
    used_tool_names = {
        td["function"]["name"]
        for td in all_tool_definitions
        if isinstance(td, dict) and isinstance(td.get("function"), dict) and td["function"].get("name")
    }

    mcp_tool_routes = {}

    for raw_config in mcp_configs:
        server_config = (
            _normalize_server_entry(raw_config.get("name"), raw_config)
            if isinstance(raw_config, dict)
            else None
        )

        if server_config is None:
            continue

        cache_key = get_mcp_cache_key(server_config)
        cached_tools = get_cached_tools(cache_key)

        if cached_tools is None:
            try:
                auth = server_config.get("auth") or {}
                

                if auth and is_token_expired(auth):
                    if auth.get("refresh_token"):
                        auth_token = await refresh_mcp_token(
                            auth, user_id, server_config
                        )
                    else:
                        auth_token = None
                else:
                    auth_token = (
                        auth.get("access_token")
                        or server_config.get("auth_token")
                    )

                async with connect_mcp(
                    server_url=server_config.get("server_url"),
                    auth_token=auth_token,
                    transport=server_config.get("transport"),
                    headers=server_config.get("headers"),
                    command=server_config.get("command"),
                    args=server_config.get("args"),
                    env=server_config.get("env"),
                    cwd=server_config.get("cwd"),
                    timeout=MCP_CONNECT_TIMEOUT,
                    user_id=user_id,
                    server_name=server_config.get("name"),
                ) as session:
                    cached_tools = await discover_tools(session)
                    print("MCP DISCOVERED TOOLS:", [t.name for t in cached_tools])

                cache_tools(cache_key, cached_tools)
                cached_tools = get_cached_tools(cache_key)

            except Exception as exc:
                if "Please authorize:" in str(exc):
                    print("MCP authorization required:", str(exc))
                else:
                    print(f"MCP discovery failed: {exc}")
                    import traceback
                    traceback.print_exc()
                continue

        cached_tools = get_cached_tools(cache_key)
        print("MCP SERVER:", server_config.get("name"))
        print("MCP DISCOVERED TOOLS:", [t["name"] for t in cached_tools])

        for tool in cached_tools:
            exposed_name = sanitize_tool_name(
                server_config["name"],
                tool["name"],
                used_tool_names,
            )

            mcp_tool_routes[exposed_name] = {
                "server_config": server_config,
                "tool_name": tool["name"],
            }

            all_tool_definitions.append({
                "type": "function",
                "function": {
                    "name": exposed_name,
                    "description": tool["description"],
                    "parameters": tool["input_schema"],
                },
            })

    return await _run_tool_loop(
        messages,
        chat_history,
        user_id,
        cancel_event,
        all_tool_definitions,
        mcp_tool_routes,
    )








