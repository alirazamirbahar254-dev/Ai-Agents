from httpx import AsyncClient
import os

from dotenv import load_dotenv
load_dotenv()
AI_Agent_Voice_STT = os.getenv("AI_Agent_Voice_STT")

if not AI_Agent_Voice_STT:
    raise RuntimeError("STT API key is missing")

async def text_to_speech(Agent_response: str) -> str:
    
    async with AsyncClient() as client:

        response = await client.post(
            "https://api.openai.com/v1/audio/speech",

            headers={
                "Authorization": f"Bearer {AI_Agent_Voice_STT}",
            },

            data={
                "model": "tts-1",
                "voice": "alloy",
                "input": Agent_response
            }
           
        )
        response.raise_for_status()
        return response.content
    