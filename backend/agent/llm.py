
from  config  import MODEL_NAME
from agent.prompts import history_title
import os
from openai import AsyncOpenAI
from dotenv import load_dotenv
load_dotenv()

api_key = os.getenv("API_KEY")
base_url = os.getenv("BASE_URL")
openai = AsyncOpenAI(api_key=api_key, base_url=base_url)

# agent loop that handles user input, memory, and tool calls.
async def ask_agent(messages, tools=None, cancel_event=None):
    if cancel_event and cancel_event.is_set():
        return None
    
    return await openai.chat.completions.create(
        model= MODEL_NAME,
        messages=messages,
        tools=tools or [],
       
    )   

# Generates a title for the chat based on its history.
async def generate_chat_title(message):
    conversation_history = [
    {"role": "user", "content": message}
]
    
    title_prompt = history_title(conversation_history)
    response = await ask_agent(title_prompt)
    return response.choices[0].message.content
