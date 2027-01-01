import token
from voice.text_to_speech import text_to_speech as tts
from voice.speech_to_text import speech_to_text as stt
from backend.controllers.chat import process_agent_message
from fastapi import UploadFile

async def process_voice(audio_file: UploadFile,chat_id: str,user_id: str,cancel_event, token: str) -> bytes:
    # convert speech to text
    text_for_agent = await stt(audio_file=audio_file)
    chat_history = [{"role": "user", "content": text_for_agent}]

    Agent_response = await process_agent_message(
    chat_history,
    chat_id,
    user_id,
    cancel_event,
    token
)
    agent_response_in_voice = await tts(Agent_response)
    return agent_response_in_voice
