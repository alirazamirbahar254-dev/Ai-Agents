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


def save_memory(chat_history, user_id, chat_id=None):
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

        return _save_memory(chat_history, user_id, cache_key, fingerprint)
    finally:
        if save_lock is not None:
            save_lock.release()


def schedule_memory_save(chat_history, user_id, chat_id):
    fingerprint = _history_fingerprint(chat_history)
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
            _memory_executor.submit(
                _save_memory_in_background,
                chat_history,
                user_id,
                chat_id,
                pending_key,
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


def _save_memory_in_background(chat_history, user_id, chat_id, pending_key):
    try:
        save_memory(chat_history, user_id=user_id, chat_id=chat_id)
    except Exception:
        logger.exception(
            "Memory extraction failed for user_id=%s, chat_id=%s",
            user_id,
            chat_id,
        )
    finally:
        with _chat_save_locks_guard:
            _pending_memory_saves.discard(pending_key)


def _save_memory(chat_history, user_id, cache_key, fingerprint):
    agent_memory = chat_history.copy()
    extracted_data = extract_memory(agent_memory)
    existing_memories = get_memory(user_id)
    duplicate_data = duplicate_check(extracted_data, existing_memories)
    duplicate_response = ask_agent(duplicate_data)
    duplicate_response = duplicate_response.choices[0].message.content
    duplicate_response = json.loads(duplicate_response)
    
    # Save the extracted memories to the database
    for memory_item in duplicate_response.get("new_memories", []):
    
        memory_key = memory_item.get("memory_key")
        value = memory_item.get("value")
        category = memory_item.get("category")
        
        if memory_key and value and category:
            # Save the memory to the database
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


#  if extracted_data and "memories" in extracted_data:
def extract_memory(conversation):

    prompt =[{ 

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

    # giving the prompt to the model to extract the memory
    response = ask_agent(prompt)
    response = response.choices[0].message.content
    # convert the response to a Python dictionary
    response = json.loads(response)
    return response



