
calender_tool = {

       "type":"function",

       "function" :{
            "name":"calender",
            "description":"Use this tool only when the user explicitly asks to add or schedule a new event or activity, such as a meeting, appointment, birthday, class, interview, or any other planned activity. "
            "If the user only mentions an event or activity without asking to schedule it, ask whether they want to add it to their personal schedule. "
            "Call this tool only after confirmation. "
            "Do not use this tool for viewing, updating, or cancelling existing events."
                },

        "parameters" :{
            "type":"object",

        "properties":{

            "title":{
                "type":"string"
            },

            "date":{
                "type":"string"
            },

            "time":{
                "type":"string"
            },

            "required": ["title", "date", "time"]
         
                       },

                       },
                        }

from datetime import datetime, timedelta

def create_event(title: str, date: str, time: str, duration: int = None):

    start_datetime = datetime.strptime(
        f"{date} {time}", "%Y-%m-%d %H:%M"
    )

    event = {
        "summary": title,
        "start": {
            "dateTime": start_datetime.isoformat(),
            "timeZone": "Asia/Karachi"
        }
    }

    if duration is not None:
        end_datetime = start_datetime + timedelta(minutes=duration)

        event["end"] = {
            "dateTime": end_datetime.isoformat(),
            "timeZone": "Asia/Karachi"
        }

    service.events().insert(
    calendarId="primary",
    body=event
).execute()