from voice.text_to_speech import text_to_speech as tts

async def audio_handler(agent_response: str) -> bytes:
    audio_bytes = await tts(agent_response)
    return audio_bytes
