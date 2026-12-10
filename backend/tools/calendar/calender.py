from google.calenderAPI import google_create_event

calender_tool = {
    "type": "function",
    "function": {
        "name": "create_event",
        "description":"Use this tool only when the user explicitly asks to add or schedule a new event or activity, such as a meeting, appointment, birthday, class, interview, or any other planned activity. "
            "If the user only mentions an event or activity without asking to schedule it, ask whether they want to add it to their personal schedule. "
            "Call this tool only after confirmation. "
            "Do not use this tool for viewing, updating, or cancelling existing events."
               ,
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "date": {"type": "string"},
                "time": {"type": "string"},
                "duration": {"type": "integer"}
            },
            "required": ["title", "date", "time"]
        }
    }
}
            
            

from datetime import datetime, timedelta

def create_event(user_id: int, title: str, date: str, time: str, duration: int = None):

    event_data = {
        "title": title,
        "date": date,
        "time": time,
        "duration": duration
    }

    return google_create_event(user_id, event_data)
   