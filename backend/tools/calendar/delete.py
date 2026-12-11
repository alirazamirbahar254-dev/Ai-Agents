from google.calenderAPI import google_delete_event

delete_tool = {
    "type": "function",
    "function": {
        "name": "delete_events",
        "description": "Delete an existing Google Calendar event using its event ID.",
        "parameters": {
            "type": "object",
            "properties": {
                "event_id": {
                    "type": "string",
                    "description": "ID of the Google Calendar event to delete."
                }
            },
            "required": ["event_id"]
        }
    }
}



def delete_events(user_id: int, event_id: str):
    return google_delete_event(user_id, event_id)