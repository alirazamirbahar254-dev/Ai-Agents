from database.db import pool

def get_memory():
    # Fetch all memory entries from the database
    with pool.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM memories where user_id = 1")  # Replace with the actual user_id if needed
            memory_entries = cursor.fetchall()

    # Convert the fetched entries into a list of dictionaries
    memory_data = [{"id": entry[0], "user_id": entry[1],"category": entry[2],"memory_key": entry[3],"value": entry[4]} for entry in memory_entries]
    return memory_data

 
       # update tables
def update_memories (new_value, memory_id):
     with pool.connection() as conn:
        with conn.cursor() as cursor:
             cursor.execute(
                  "update memories set value = %s, updated_at = CURRENT_TIMESTAMP  where id = %s",(new_value, memory_id)
             )
