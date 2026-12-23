from tools.math.calculator import calculator_tool,calculator;
from tools.web.web_search import web_search_tool, web_search;
from tools.calendar.calender import calender_tool,create_event;
from tools.calendar.read import read_tool,read_events;
from tools.calendar.update import update_tool,update_events;
from tools.calendar.delete import delete_events, delete_tool

TOOLS = {

    "calculator":{
        "function": calculator,
        "definition": calculator_tool,
    },

    "web_search":{
        "function": web_search,
        "definition": web_search_tool
    },

    "create_event": {
        "function": create_event,
        "definition": calender_tool
    },

    "read_events": {
        "function": read_events,
        "definition": read_tool
    },

    "update_events": {
        "function": update_events,
        "definition": update_tool
    },

    "delete_events": {
        "function": delete_events,
        "definition": delete_tool
    },
       
}

TOOL_DEFINITIONS = [tool["definition"] for tool in TOOLS.values()]





