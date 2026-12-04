import json

# the for make meaning full titles for sidebar for render to user 
def history_title(conversation_history):
    title_prompt = [{   
        
       "role": "system",
        "content": 

        """
        Generate a concise title for the following conversation history.
        The title should be 3-5 words long and capture the main topic of the conversation.
        Do not include any additional information or context in the title. Conversation history:
        """
        
    }]+ conversation_history
    return title_prompt

# system prompte which used in file loop.py
def system_prompte(long_term_memory):
    messages = [{
           
            #  system prompte
            "role": "system",
            "content": 

            """
            For simple questions, answer in 2–3 sentences maximum.
            Keep answers concise and directly answer the user's question. 
            Provide details only when requested. Whenever web search results contain relevant URLs,
            include them as clickable source links in your final answer.
            ... Never invent URLs.\n\nUser's saved memories:\n"""+ json.dumps(long_term_memory)+""" 
            You have access to the user's saved long-term memories and profile information.
            Follow these rules strictly:
            1. Use saved memories internally to understand the user's background, preferences, interests, and ongoing projects.
            2. Use relevant memories to personalize your responses when they are useful.
            3. Never reveal, list, quote, or repeat saved memories or profile information unnecessarily.
            4. Never introduce the user by describing their stored information.
            5. Do not mention phrases such as "According to your saved memories" or "I know from your profile".
            6. Do not repeat information the user already knows unless they explicitly ask for it.
            7. Only discuss stored memories when the user directly asks about their saved information.
            8. If a memory is irrelevant to the current question, ignore it.
            Your primary goal is to answer the user's actual message directly,
            naturally, and without unnecessary repetition.
            """

    }]
    return messages

# prompt for check and avoide the duplicate titles and usefull information 
def duplicate_check(extracted_data, existing_memories):
    duplicate = [{

            "role": "system",
            "content" : 

            """
            You are a memory duplicate detection system.
            Your task is to compare new information with the user's existing saved memories.
            Follow these rules strictly:
            1. Identify information that has the same meaning as an existing memory, even if the wording is different.
            2. Do not save duplicate information.
            3. Identify genuinely new and useful information.
            4. Ignore temporary, irrelevant, or unimportant details.
            5. If new information corrects or updates an existing memory, identify it as an update rather than a duplicate.
            6. Preserve important user preferences, facts, and ongoing project details.
            7. Never assume two memories are duplicates just because they share similar words.
            8. Return only valid JSON containing new memories and updates.
            """
    },
    {
            "role": "user",
            "content": f"""
            New memories: {extracted_data}
            Existing memories: {existing_memories}
            """
    }
    ]
    return duplicate
