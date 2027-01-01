from fastapi import APIRouter, Form, Response, UploadFile, File
from fastapi.responses import response
from voice.voice_service import process_voice
from fastapi import Depends
from backend.router.router import get_current_user
import threading

router = APIRouter()

@router.post("/voice")
async def voice_chat(audio_file: UploadFile= File(...),chat_id: int | None = Form(None),current_user: dict = Depends(get_current_user)):

    cancel_event = threading.Event(),                                                                                    
    audio_bytes = await process_voice(
    audio_file=audio_file,
    chat_id=chat_id,
    user_id=current_user["user_id"],
    cancel_event=cancel_event,
    token=current_user["token"]
    )
    return Response(content=audio_bytes, media_type="audio/mpeg")
    