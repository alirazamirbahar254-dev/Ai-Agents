from fastapi import UploadFile
from httpx import AsyncClient
import os
import UploadFile

from dotenv import load_dotenv
load_dotenv()
AI_Agent_Voice_STT = os.getenv("AI_Agent_Voice_STT")

if not AI_Agent_Voice_STT:
    raise RuntimeError("STT API key is missing")

async def speech_to_text(audio_file: UploadFile) -> str:
    audio_file = await audio_file.read()

    async with AsyncClient() as client:

        response = await client.post(
            "https://api.openai.com/v1/audio/transcriptions",

            headers={
                "Authorization": f"Bearer {AI_Agent_Voice_STT}",
            },

            data={
                "model": "whisper-1",
            },
           
            files={
                "file": (
                    audio_file.filename,
                    audio_file,
                    audio_file.content_type
                )
            },
        )
        response.raise_for_status()
        return response.json()["text"]