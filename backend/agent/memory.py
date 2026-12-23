from agent.llm import ask_agent
from database.db import pool
from agent.prompts import duplicate_check
from controllers.memory import get_memory
from controllers.memory import update_memories
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import logging
from threading import Lock
import asyncio

logger = logging.getLogger(__name__)

_memory_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="memory-extraction")
_saved_chat_fingerprints = {}
_pending_memory_saves = set()
_chat_save_locks = {}
_chat_save_locks_guard = Lock()


def _history_fingerprint(chat_history):
    return sha256(
        json.dumps(chat_history, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def save_memory(*chat_history, user_id, chat_id=None):
    cache_key = (user_id, chat_id) if chat_id is not None else None
    fingerprint = None
    save_lock = None

    if cache_key is not None:
        fingerprint = _history_fingerprint(chat_history)
        with _chat_save_locks_guard:
            save_lock = _chat_save_locks.setdefault(cache_key, Lock())

        save_lock.acquire()

    try:
        if cache_key is not None:
            with _chat_save_locks_guard:
                if _saved_chat_fingerprints.get(cache_key) == fingerprint:
                    return False

        return _save_memory(*chat_history, user_id=user_id, cache_key=cache_key, fingerprint=fingerprint)
    finally:
        if save_lock is not None:
            save_lock.release()


def schedule_memory_save(*chat_history, user_id, chat_id):
    fingerprint = _history_fingerprint(chat_history[0] if len(chat_history) == 1 and isinstance(chat_history[0], list) else chat_history)
    cache_key = (user_id, chat_id)
    pending_key = (cache_key, fingerprint)

    with _chat_save_locks_guard:
        if (
            _saved_chat_fingerprints.get(cache_key) == fingerprint
            or pending_key in _pending_memory_saves
        ):
            return False

        _pending_memory_saves.add(pending_key)

        try:
          asyncio.create_task(
                _run_memory_save(
                    chat_history[0] if len(chat_history) == 1 and isinstance(chat_history[0], list) else chat_history,
                    user_id,
                    chat_id,
                    pending_key,
                )
)
        except Exception:
            _pending_memory_saves.discard(pending_key)
            logger.exception(
                "Could not schedule memory extraction for user_id=%s, chat_id=%s",
                user_id,
                chat_id,
            )
            return False

    return True


async def _run_memory_save(chat_history, user_id, chat_id, pending_key):
    try:
        await _save_memory(
            chat_history,
            user_id=user_id,
            cache_key=(user_id, chat_id),
            fingerprint=pending_key[1],
        )

    except Exception:
        logger.exception(
            "Memory extraction failed for user_id=%s, chat_id=%s",
            user_id,
            chat_id,
        )
    finally:
        with _chat_save_locks_guard:
            _pending_memory_saves.discard(pending_key)

async def _save_memory(*chat_history, user_id, cache_key, fingerprint):
    agent_memory = list(chat_history)
    extracted_data = await extract_memory(agent_memory)
    existing_memories = get_memory(user_id)
    duplicate_data = duplicate_check(extracted_data, existing_memories)
    duplicate_response = await ask_agent(duplicate_data)
    duplicate_response = duplicate_response.choices[0].message.content
    duplicate_response = json.loads(duplicate_response)

    # Save the extracted memories to the database
    for memory_item in duplicate_response.get("new_memories", []):
        memory_key = memory_item.get("memory_key")
        value = memory_item.get("value")
        value = json.dumps(value)
        category = memory_item.get("category")

        if memory_key and value and category:
            with pool.connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO memories (user_id,memory_key, value, category) VALUES (%s, %s, %s, %s)",
                        (user_id, memory_key, value, category)
                    )

    for memory_item in duplicate_response.get("updates", []):
        update_memories(
            memory_item.get("new_value"),
            memory_item.get("existing_memory_id"),
            user_id
        )

    if cache_key is not None:
        with _chat_save_locks_guard:
            _saved_chat_fingerprints[cache_key] = fingerprint

    return True


async def extract_memory(conversation):
    prompt = [
        {
            "role": "system",
            "content": """
            Extract useful long-term information from the conversation.
            Return a JSON object with a memories list.
            Each memory must contain:
            - category
            - memory_key
            - value

            If no useful information is found, return:
            {"memories": []}
            """
        },
        {
            "role": "user",
            "content": json.dumps(conversation)
        }
    ]

    response = await ask_agent(prompt)
    response = response.choices[0].message.content
    response = json.loads(response)
    return response
