# Manages the agent loop, executes requested tools, and returns results to the LLM.
from agent.llm import ask_agent
from agent.memory import memory
from controllers.memory import get_memory
from tools import TOOLS
from tools import TOOL_DEFINITIONS 
import json

def run_agent(user_input, chat_history):
        
        memory.append(({"role": "user", "content": user_input}))
        long_term_memory = get_memory()
        messages = [
           
        {
            #  system prompte
            "role": "system",
            "content": """For simple questions, answer in 2–3 sentences maximum.
            Keep answers concise and directly answer the user's question. 
            Provide details only when requested. Whenever web search results contain relevant URLs,
            include them as clickable source links in your final answer.
            ... Never invent URLs.\n\nUser's saved memories:\n"""+ json.dumps(long_term_memory)+""" 
            You have access to the user's saved long-term memories and profile information.
            Follow these rules strictly:
            1. Use saved memories internally to understand the user's background, preferences, interests, and ongoing projects.
            2. Use relevant memories to personalize your responses when they are useful.
            3. Never reveal, list, quote, or repeat saved memories or profile information unnecessarily.
            4. Never introduce the user by describing their stored information.
            5. Do not mention phrases such as "According to your saved memories" or "I know from your profile".
            6. Do not repeat information the user already knows unless they explicitly ask for it.
            7. Only discuss stored memories when the user directly asks about their saved information.
            8. If a memory is irrelevant to the current question, ignore it.

            Your primary goal is to answer the user's actual message directly, naturally, and without unnecessary repetition."""

        },

        ] + chat_history

        response = ask_agent(messages, tools = TOOL_DEFINITIONS)
        
        while response.choices[0].message.tool_calls:

            # model out put
            # memory.append(response.choices[0].message.model_dump())
            messages.append(response.choices[0].message.model_dump())
            chat_history.append(response.choices[0].message.model_dump())

            for tool_call in response.choices[0].message.tool_calls:
                tool_name = tool_call.function.name
                args = json.loads(tool_call.function.arguments)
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
              
            response = ask_agent(messages, tools = TOOL_DEFINITIONS)

        chat_history.append({
                    "role": "assistant",
                    "content": response.choices[0].message.content
        })

        return response.choices[0].message.content


