from agent.memory import memory
from database.db import pool
from agent.llm import generate_chat_title
def switch_new_chat():
        memory.clear()  # Clear the current memory when switching chats

def create_new_chat(message):
    chat_title = generate_chat_title(message)  # Generate a title for the new chat

    with pool.connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute(
                "INSERT INTO chats (user_id, title) VALUES (1, %s) RETURNING id", (chat_title,)
            )
            chat_id = cursor.fetchone()[0]
    return chat_id  


def save_message (chat_id, role, content):
     with pool.connection() as conn:
          with conn.cursor() as cursor:
               cursor.execute(
                    "insert into messages (chat_id, role, content) values (%s, %s, %s)",
                    (chat_id, role, content)
               )



