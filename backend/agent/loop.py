# Manages the agent loop, executes requested tools, and returns results to the LLM.
from agent.llm import ask_agent
from agent.prompts import system_prompte
from controllers.memory import get_memory
from tools import TOOLS
from tools import TOOL_DEFINITIONS 
import json

async def run_agent(chat_history, user_id,cancel_event):
       
        long_term_memory = get_memory(user_id)

# the function inported from agent.prompt file
        messages = system_prompte(long_term_memory) + chat_history
        
        response = await ask_agent(messages, tools = TOOL_DEFINITIONS, cancel_event=cancel_event)
        while response.choices[0].message.tool_calls:
            if cancel_event.is_set():
                return None
            
            # model out put
            # memory.append(response.choices[0].message.model_dump())

            messages.append(response.choices[0].message.model_dump())
            chat_history.append(response.choices[0].message.model_dump())

            for tool_call in response.choices[0].message.tool_calls:
                tool_name = tool_call.function.name
                args = json.loads(tool_call.function.arguments)

                # Pass authenticated user_id to calendar tools
                if tool_name in ["create_event", "read_events", "update_events", "delete_events"]:
                    args["user_id"] = user_id

                print(f"{tool_name} tool executed!")
                print("Tool arguments:", args)
                result = TOOLS[tool_name]["function"](**args)

                chat_history.append({
                     
                    "role":"tool",
                    "tool_call_id": tool_call.id,
                    "content": str(result)

                })

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": str(result)
                })
              
            response = await ask_agent(messages, tools = TOOL_DEFINITIONS)

        chat_history.append({
                    "role": "assistant",
                    "content": response.choices[0].message.content
        })

        return response.choices[0].message.content


