from agent.llm import ask_agent
from database.db import connection, cursor
import json
memory = [ {"role": "user", "content": "I am learning Python and building an AI agent."},
    {"role": "assistant", "content": "That's great!"}]

# Save the current memory
def save_memory():
    agent_memory = memory.copy()
    extracted_data = extract_memory(agent_memory)

    # Save the extracted memories to the database
    for memory_item in extracted_data.get("memories", []):

        user_id = 1
        memory_key = memory_item.get("memory_key")
        value = memory_item.get("value")
        category = memory_item.get("category")

        if memory_key and value and category:
            # Save the memory to the database
            cursor.execute(
                "INSERT INTO memories (user_id,memory_key, value, category) VALUES (%s, %s, %s, %s)",
                (user_id, memory_key, value, category)
            )

    connection.commit()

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


save_memory()





