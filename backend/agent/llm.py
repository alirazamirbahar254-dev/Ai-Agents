from dotenv import load_dotenv
load_dotenv()

from  config  import MODEL_NAME, VISION_BASE_URL
from agent.prompts import history_title
import os
import httpx
import asyncio

from openai import AsyncOpenAI

api_key = os.getenv("API_KEY")
base_url = os.getenv("BASE_URL")
openai = AsyncOpenAI(api_key=api_key, base_url=base_url)

# # agent loop that handles user input, memory, and tool calls.
# async def ask_agent(messages, tools=None, cancel_event=None):
#         if cancel_event and cancel_event.is_set():
#             return None
#         try:
#             return await openai.chat.completions.create(
#                 model=MODEL_NAME,
#                 messages=messages,
#                 tools=tools or [],
#             )
#         except Exception as e:
#             print("NVIDIA ERROR:", repr(e))
#             if hasattr(e, "response"):
#                 print("NVIDIA ERROR BODY:", e.response.text)
#             raise

async def ask_agent(messages, tools=None, cancel_event=None):
    if cancel_event and cancel_event.is_set():
        return None

    try:
        payload = {
            "model": MODEL_NAME,
            "messages": messages
        }

        if tools:
            payload["tools"] = tools

        return await openai.chat.completions.create(**payload)

    except Exception as e:
        print("NVIDIA ERROR:", repr(e))
        if hasattr(e, "response"):
            print("NVIDIA ERROR BODY:", e.response.text)
        raise
    
async def analyze_image(image_data, question="Describe this image."):

    groq_api_key = os.getenv("GROQ_API_KEY")

    if not groq_api_key:
        raise ValueError("GROQ_API_KEY is missing")

    payload = {
        "model": "qwen/qwen3.8-27b",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": question},
                    {
                        "type": "image_url",
                        "image_url": {"url": image_data}
                    }
                ]
            }
        ],
        "max_completion_tokens": 1024,
        "temperature": 0.2
    }

    headers = {
        "Authorization": f"Bearer {groq_api_key}",
        "Content-Type": "application/json"
    }

    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload
        )

    if response.status_code != 200:
        response.raise_for_status()

    return response.json()["choices"][0]["message"]["content"]


# Generates a title for the chat based on its history.
async def generate_chat_title(message):
    conversation_history = [
    {"role": "user", "content": message}
]
    
    title_prompt = history_title(conversation_history)
    response = await ask_agent(title_prompt)
    return response.choices[0].message.content





