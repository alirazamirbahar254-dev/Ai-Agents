from google.calenderAPI import google_update_event

update_tool = {
    "type": "function",
    "function": {
        "name": "update_events",
        "description": "Update an existing Google Calendar event.",
        "parameters": {
            "type": "object",
            "properties": {
                "event_id": {
                    "type": "string",
                    "description": "ID of the event to update."
                },
                "summary": {
                    "type": "string"
                },
                "description": {
                    "type": "string"
                },
                "start_time": {
                    "type": "string",
                    "description": "New start time in ISO 8601 format."
                },
                "end_time": {
                    "type": "string",
                    "description": "New end time in ISO 8601 format."
                }
            },
            "required": ["event_id"]
        }
    }
}

def update_events(
    user_id: int,
    event_id: str,
    summary: str = None,
    description: str = None,
    start_time: str = None,
    end_time: str = None
):
    event_data = {}

    if summary is not None:
        event_data["summary"] = summary

    if description is not None:
        event_data["description"] = description

    if start_time is not None:
        event_data["start"] = {
            "dateTime": start_time,
            "timeZone": "Asia/Karachi"
        }

    if end_time is not None:
        event_data["end"] = {
            "dateTime": end_time,
            "timeZone": "Asia/Karachi"
        }

    if not event_data:
        return {
            "success": False,
            "message": "No update details provided."
        }

    return google_update_event(user_id, event_id, event_data)