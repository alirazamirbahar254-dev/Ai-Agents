from datetime import datetime, timedelta
from google.calenderAPI import google_read_events

read_tool = {

    "type":"function",

    "function":{

        "name":"read_events",
        "description":"""Fetch the user's Google Calendar events for a specified date or date range.
                         Supports filtering by start time, end time, maximum number of results, and an optional search query.
                         Use this tool when the user asks to view, find, or list calendar events or meetings.""",

    "parameters":{

        "type":"object",
        "properties":{

                "min_time": {"type": "string"},
                "max_time": {"type": "string"},
                "max_results": {"type": "integer"},
                "query": {"type": "string"},

        },

    "required": ["min_time", "max_time", "max_results"]

    }
    },

}

def read_events(user_id: int,min_time:str, max_time:str, max_results:int, query:str = None):
    event_data = {
       "min_time":min_time,
       "max_time":max_time,
       "max_results":max_results,
       "query":query

    }

    return google_read_events(user_id, event_data)