from agent.memory import memory
from database.db import pool
from agent.llm import generate_chat_title

def switch_new_chat():
        memory.clear()  # Clear the current memory when switching chats
# craete a new function
def create_new_chat(message):
    chat_title = generate_chat_title(message)  # Generate a title for the new chat
    with pool.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO chats (user_id, title) VALUES (1, %s) RETURNING id", (chat_title,)
            )

            chat_id = cursor.fetchone()[0]
            if chat_id is None:
                raise Exception("Failed to create a new chat.")
            else:
                return chat_id  

# craete a new function to save message in the database
def save_message (chat_id, role, content):
     with pool.connection() as conn:
          with conn.cursor() as cursor:
               cursor.execute(
                    "insert into messages (chat_id, role, content) values (%s, %s, %s)",
                    (chat_id, role, content)
               )

# create a new function to get the title of the chat
def get_title(chat_id):
      with pool.connection() as conn:
            with conn.cursor() as curser:
                  curser.execute("select title from chats where id = %s", (chat_id,))
                  result = curser.fetchone()[0]

                  if result is None:
                      return None
                  else:  
                      return result[0]


# create a new function to get all title of the chat
def get_all_titles():
      with pool.connection() as conn:
            with conn.cursor() as curser:
                  curser.execute("select id, title from chats where user_id = 1 ORDER BY created_at DESC")
                  results = curser.fetchall()
                  return [(result[0], result[1]) for result in results]

# create a new function to get the chat history
def get_chat_history(chat_id):
     with pool.connection() as conn:
          with conn.cursor() as cursor:
               cursor.execute(
                    "select role, content from messages where chat_id = %s order by created_at asc", (chat_id,)
               )
               results = cursor.fetchall()
               return [{"role": result[0], "content": result[1]} for result in results]
          
