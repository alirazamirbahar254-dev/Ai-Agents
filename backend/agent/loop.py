# Manages the agent loop, executes requested tools, and returns results to the LLM.
from agent.llm import ask_agent
from agent.memory import memory
from controllers.memory import get_memory
from tools import TOOLS
from tools import TOOL_DEFINITIONS 
import json

def run_agent(user_input):
        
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
            ... Never invent URLs.\n\nUser's saved memories:\n"""+ json.dumps(long_term_memory)
        },

        ]+ memory

        
        response = ask_agent(messages, tools = TOOL_DEFINITIONS)
        
        while response.choices[0].message.tool_calls:

            # model out put
            memory.append(response.choices[0].message.model_dump())
            messages.append(response.choices[0].message.model_dump())
            
            for tool_call in response.choices[0].message.tool_calls:
                tool_name = tool_call.function.name
                args = json.loads(tool_call.function.arguments)
                print(f"{tool_name} tool executed!")
                print("Tool arguments:", args)
                result = TOOLS[tool_name]["function"](**args)

                memory.append({
                     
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

        memory.append({
                    "role": "assistant",
                    "content": response.choices[0].message.content
        })

        return response.choices[0].message.content


