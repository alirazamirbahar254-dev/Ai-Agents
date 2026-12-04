from agent.llm import ask_agent
from database.db import pool
from agent.prompts import duplicate_check
from controllers.memory import get_memory
from controllers.memory import update_memories
import json

memory = []
# Save the current memory
def save_memory(chat_history):
    agent_memory = chat_history.copy()
    extracted_data = extract_memory(agent_memory)
    existing_memories = get_memory()
    duplicate_data = duplicate_check(extracted_data, existing_memories)
    duplicate_response = ask_agent(duplicate_data)
    duplicate_response = duplicate_response.choices[0].message.content
    duplicate_response = json.loads(duplicate_response)
    print(duplicate_response)
    
    # Save the extracted memories to the database
    for memory_item in duplicate_response.get("new_memories", []):
    
        user_id = 1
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
        memory_item.get("existing_memory_id")
    )
       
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



