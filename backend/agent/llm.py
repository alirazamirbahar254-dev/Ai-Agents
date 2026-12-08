
from  config  import MODEL_NAME
from agent.prompts import history_title
import os
from openai import OpenAI
from dotenv import load_dotenv
load_dotenv()

api_key = os.getenv("API_KEY")
base_url = os.getenv("BASE_URL")
openai = OpenAI(api_key=api_key, base_url=base_url)

# agent loop that handles user input, memory, and tool calls.
def ask_agent(messages, tools=None):
    return openai.chat.completions.create(
        model= MODEL_NAME,
        messages=messages,
        tools=tools or []
    )   

# Generates a title for the chat based on its history.
def generate_chat_title(message):
    conversation_history = [
    {"role": "user", "content": message}
]
    
    title_prompt = history_title(conversation_history)
    response = ask_agent(title_prompt)
    return response.choices[0].message.content
