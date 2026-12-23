from database.db import pool
from agent.llm import generate_chat_title
import bcrypt,hmac,re
import json
# craete a new function
async def create_new_chat(message, user_id=1):
    try:
        chat_title = await generate_chat_title(message)
    except Exception:
        chat_title = "New Chat"# Generate a title for the new chat
    with pool.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO chats (user_id, title) VALUES (%s, %s) RETURNING id",
                (user_id, chat_title)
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
# delete title from table 
def delete_chat(chat_id, user_id):
    with pool.connection() as conn:
        with conn.cursor() as cursor:
            
            cursor.execute(
                "DELETE FROM messages WHERE chat_id = %s",
                (chat_id,)
            )

            cursor.execute(
                "SELECT id, user_id FROM chats WHERE id = %s",
                (chat_id,)
            )

            cursor.execute(
                "DELETE FROM chats WHERE id = %s AND user_id = %s",
                (chat_id, user_id)
            )

            return cursor.rowcount > 0
            
# create a new function to get all title of the chat
def get_all_titles(user_id=1):
      with pool.connection() as conn:
            with conn.cursor() as curser:
                  curser.execute(
                       "select id, title from chats where user_id = %s ORDER BY created_at DESC",
                       (user_id,)
                  )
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

def get_owned_chat_history(chat_id, user_id):
     with pool.connection() as conn:
          with conn.cursor() as cursor:
               cursor.execute(
                    """
                    SELECT messages.role, messages.content
                    FROM chats
                    LEFT JOIN messages ON messages.chat_id = chats.id
                    WHERE chats.id = %s AND chats.user_id = %s
                    ORDER BY messages.created_at ASC, messages.id ASC
                    """,
                    (chat_id, user_id)
               )
               results = cursor.fetchall()

               if not results:
                    return None

               return [
                    {"role": role, "content": content}
                    for role, content in results
                    if role is not None
               ]

          
def register_user(name, email, password):

    passwordregex = r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,64}$"
    if not re.match(passwordregex, password):
       return {"message":"🔐 Password must contain at least 8 characters, one letter, one number, and one special character."}
    
    emailregex = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$"
    if not re.match(emailregex, email):
         return {"message":"Please enter a valid 📧 Email address"}
    
    hashed_password = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt()
    ).decode("utf-8")
    with pool.connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute(
                "SELECT id FROM users WHERE email = %s",
                 (email,)
            )

            if cursor.fetchone():
                return False

            
            cursor.execute(
                "INSERT INTO users (name, email, password) VALUES (%s, %s, %s)",
                (name, email, hashed_password)
            )

def login_user(email, password):
    with pool.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id, name, email, password FROM users WHERE email = %s",
                (email,)
            )
            user = cursor.fetchone()
            if not user:
                return False
            
            stored_password = user[3]
            password_bytes = password.encode("utf-8")
            stored_hash = None

            if stored_password.startswith(("$2a$", "$2b$", "$2y$")):
                stored_hash = stored_password.encode("utf-8")
            elif stored_password.startswith(r"\x"):
                try:
                    stored_hash = bytes.fromhex(stored_password[2:])
                except ValueError:
                    return False
                if not stored_hash.startswith((b"$2a$", b"$2b$", b"$2y$")):
                    return False

            if stored_hash is not None:
                try:
                    password_matches = bcrypt.checkpw(password_bytes, stored_hash)
                except ValueError:
                    return False
                if password_matches and stored_password.startswith(r"\x"):
                    cursor.execute(
                        "UPDATE users SET password = %s WHERE id = %s",
                        (stored_hash.decode("utf-8"), user[0])
                    )
            else:
                password_matches = hmac.compare_digest(
                    password_bytes,
                    stored_password.encode("utf-8")
                )

                if password_matches:
                    upgraded_password = bcrypt.hashpw(
                        password_bytes,
                        bcrypt.gensalt()
                    ).decode("utf-8")
                    cursor.execute(
                        "UPDATE users SET password = %s WHERE id = %s",
                        (upgraded_password, user[0])
                    )

            if password_matches:
                return {
                    "id": user[0],
                    "name": user[1],
                    "email": user[2]
                }

            return False

def save_mcp_server(user_id, server_configs):
    if isinstance(server_configs, dict):
        server_configs = [server_configs]

    valid_configs = []
    for server in server_configs or []:
        if not isinstance(server, dict) or not server.get("name"):
            continue
        transport = (server.get("transport") or "").lower().replace("_", "-")
        if transport == "stdio" and not server.get("command"):
            continue
        if transport in ("sse", "streamable-http", "http") and not server.get("server_url"):
            continue
        valid_configs.append(server)

    if not valid_configs:
        return

    with pool.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT mcp_servers FROM users WHERE id = %s FOR UPDATE",
                (user_id,)
            )

            result = cursor.fetchone()
            existing_servers = result[0] if result and isinstance(result[0], list) else []

            servers = {
                server["name"]: server
                for server in existing_servers
                if isinstance(server, dict) and server.get("name")
            }

            for server in valid_configs:
                name = server["name"]
                merged = dict(server)
                prev = servers.get(name)
                if isinstance(prev, dict):
                    if not merged.get("oauth_tokens") and prev.get("oauth_tokens"):
                        merged["oauth_tokens"] = prev["oauth_tokens"]
                    if not merged.get("oauth_client_info") and prev.get("oauth_client_info"):
                        merged["oauth_client_info"] = prev["oauth_client_info"]
                servers[name] = merged

            cursor.execute(
                """
                UPDATE users
                SET mcp_servers = %s::jsonb
                WHERE id = %s
                """,
                (json.dumps(list(servers.values())), user_id)
            )


def delete_mcp_server(user_id, server_name: str) -> bool:
    if not isinstance(server_name, str) or not server_name.strip():
        return False

    target = server_name.strip().lower()
    with pool.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT mcp_servers FROM users WHERE id = %s FOR UPDATE",
                (user_id,)
            )
            result = cursor.fetchone()
            existing_servers = result[0] if result and isinstance(result[0], list) else []

            kept = [
                server
                for server in existing_servers
                if not (
                    isinstance(server, dict)
                    and isinstance(server.get("name"), str)
                    and server["name"].strip().lower() == target
                )
            ]

            if len(kept) == len(existing_servers):
                return False

            cursor.execute(
                """
                UPDATE users
                SET mcp_servers = %s::jsonb
                WHERE id = %s
                """,
                (json.dumps(kept), user_id)
            )
            return True


def get_mcp_servers(user_id):
    with pool.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT mcp_servers FROM users WHERE id = %s",
                (user_id,)
            )
            result = cursor.fetchone()
            return result[0] if result and isinstance(result[0], list) else []