
def history_title(conversation_history):
    title_prompt = [{   
        
       "role": "system",
        "content":  """Generate a concise title for the following conversation history.
        The title should be 3-5 words long and capture the main topic of the conversation.
        Do not include any additional information or context in the title. Conversation history:"""
        
    }]+ conversation_history
    return title_prompt