from httpx import AsyncClient
import os
from dotenv import load_dotenv
load_dotenv()
AI_Agent_Voice_STT = os.getenv("AI_Agent_Voice_STT")

async def speech_to_text(audio_file: str) -> str:

    async with AsyncClient() as client:
        with open(audio_file, "rb") as f:
            audio_data = f.read()

        response = await client.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={
                "Authorization": f"Bearer {AI_Agent_Voice_STT}",
                "Content-Type": "multipart/form-data",
            },
            files={"file": ("audio.wav", audio_data, "audio/wav")},
        )
        return response.json()["text"]