import fastapi import APIRouter, UploadFile, File
from fastapi.responses import response
from voice.voice_service import process_voice

router = APIRouter()

@router.post("/voice")
async def voice_chat(audio_file: UploadFile= File(...)):
    if not isinstance(audio_file, UploadFile):
        raise ValueError("Invalid audio file")

    audio_bytes = await process_voice(audio_file)
    return response(content=audio_bytes, media_type="audio/mpeg")
    