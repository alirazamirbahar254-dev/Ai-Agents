import token
from voice.text_to_speech import text_to_speech as tts
from voice.speech_to_text import speech_to_text as stt
from backend.controllers.chat import get_chat_history, process_agent_message, save_message
from backend.controllers.memory import schedule_memory_save
from fastapi import UploadFile

async def process_voice(audio_file: UploadFile,chat_id: str,user_id: str,cancel_event, token: str) -> bytes:
    # convert speech to text
    text_for_agent = await stt(audio_file=audio_file)
        # Create or reuse chat
    if chat_id is None:
        chat_id = await create_new_chat(text_for_agent, user_id)

    # Save user message
    save_message(chat_id, "user", text_for_agent)
    chat_history = get_chat_history(chat_id)
    
    Agent_response = await process_agent_message(
    chat_history,
    chat_id,
    user_id,
    cancel_event,
    token
)
        # Save assistant response
    save_message(chat_id, "assistant", Agent_response)

    # Get updated chat history
    chat_history = get_chat_history(chat_id)

    # Save memory
    schedule_memory_save(
        chat_history,
        user_id=user_id,
        chat_id=chat_id
    )

    agent_response_in_voice = await tts(Agent_response)
    return agent_response_in_voice
