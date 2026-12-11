from google.google_db import (
    get_google_credentials,
    refresh_google_token,
    GoogleRefreshError,
    GoogleTokenMissingError,
)
from google.google_services import get_google_calendar_service
import psycopg
from config import GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
from datetime import datetime, timedelta
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from zoneinfo import ZoneInfo
import logging
import json

logger = logging.getLogger(__name__)

def _has_google_error_reason(exc, expected_reason):
    try:
        error = json.loads(exc.content).get("error")
    except (AttributeError, TypeError, ValueError):
        return False

    if not isinstance(error, dict):
        return False
    details = error.get("errors", [])
    return isinstance(details, list) and any(
        isinstance(detail, dict) and detail.get("reason") == expected_reason
        for detail in details
    )


def _parse_google_datetime(value):
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Karachi"))


def _find_conflicts(service, start_time, end_time):
    response = service.freebusy().query(body={
        "timeMin": start_time.isoformat(),
        "timeMax": end_time.isoformat(),
        "timeZone": "Asia/Karachi",
        "items": [{"id": "primary"}],
    }).execute()

    calendar = response.get("calendars", {}).get("primary", {})
    return [
        (_parse_google_datetime(item["start"]), _parse_google_datetime(item["end"]))
        for item in calendar.get("busy", [])
    ]


def _is_occupied(start_time, end_time, busy_periods):
    return any(start_time < busy_end and end_time > busy_start
               for busy_start, busy_end in busy_periods)


def _suggest_alternatives(service, requested_start, duration):
    search_start = requested_start + timedelta(minutes=30)
    search_end = search_start + timedelta(hours=12)
    busy_periods = _find_conflicts(service, search_start, search_end)
    alternatives = []

    candidate = search_start
    while candidate < search_end and len(alternatives) < 3:
        candidate_end = candidate + timedelta(minutes=duration)
        if not _is_occupied(candidate, candidate_end, busy_periods):
            alternatives.append({
                "date": candidate.strftime("%Y-%m-%d"),
                "time": candidate.strftime("%H:%M"),
                "duration": duration,
            })
        candidate += timedelta(minutes=30)

    return alternatives


def google_create_event(user_id, event_data):
    try:
        stored_credentials = get_google_credentials(user_id)

        if not stored_credentials:
            return {
                "connected": False,
                "error": f"No Google credential row found for user_id={user_id}",
            }

        access_token, refresh_token, expiry = stored_credentials
        if not access_token and not refresh_token:
            return {
                "connected": False,
                "error": f"Google access and refresh tokens are missing for user_id={user_id}",
            }

        credentials = Credentials(
            token=access_token,
            refresh_token=refresh_token,
            expiry=expiry,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=GOOGLE_CLIENT_ID,
            client_secret=GOOGLE_CLIENT_SECRET,
        )

        credentials = refresh_google_token(credentials, user_id)
        service = build("calendar", "v3", credentials=credentials)

        title = event_data["title"]
        date = event_data["date"]
        time = event_data["time"]
        duration = event_data.get("duration") or 60

        start_time = datetime.fromisoformat(f"{date}T{time}").replace(
            tzinfo=ZoneInfo("Asia/Karachi")
        )
        end_time = start_time + timedelta(minutes=duration)

        busy_periods = _find_conflicts(service, start_time, end_time)
        if _is_occupied(start_time, end_time, busy_periods):
            return {
                "connected": True,
                "occupied": True,
                "error": "The requested time overlaps an existing Google Calendar event.",
                "suggested_alternatives": _suggest_alternatives(
                    service,
                    start_time,
                    duration,
                ),
            }

        event = {
            "summary": title,
            "start": {
                "dateTime": start_time.isoformat(),
                "timeZone": "Asia/Karachi",
            },
            "end": {
                "dateTime": end_time.isoformat(),
                "timeZone": "Asia/Karachi",
            },
        }
       
        try:
            created_event = service.events().insert(
                calendarId="primary",
                body=event,
            ).execute()
        except HttpError as exc:
            if exc.resp.status == 401:
                credentials = refresh_google_token(credentials, user_id, force=True)
                service = build("calendar", "v3", credentials=credentials)
                created_event = service.events().insert(
                    calendarId="primary",
                    body=event,
                ).execute()
               
        
            else:
                raise
        print("START:", start_time.isoformat())
        print("END:", end_time.isoformat())
        print("GOOGLE:", created_event["start"])
        return {
            "success": True,
            "event_id": created_event["id"],
            "event_link": created_event.get("htmlLink"),
        }
      

    except GoogleRefreshError as exc:
        logger.exception("Google refresh failed for user_id=%s", user_id)
        return {"connected": False, "error": str(exc)}
    except GoogleTokenMissingError as exc:
        logger.exception("Google refresh token missing for user_id=%s", user_id)
        return {"connected": False, "error": str(exc)}
    except HttpError as exc:
        status_code = exc.resp.status
        logger.exception("Google Calendar API error for user_id=%s, status=%s", user_id, status_code)
        if status_code == 401:
            detail = "Google authentication was rejected. Reconnect Google Calendar and try again."
        elif status_code == 403 and _has_google_error_reason(exc, "insufficientPermissions"):
            detail = "Google Calendar availability permission is missing. Reconnect Google Calendar and approve the availability permission."
        elif status_code == 403:
            detail = "Google Calendar API access was denied. Check that the Calendar API is enabled and authorized."
        elif status_code == 429:
            detail = "Google Calendar API quota was exceeded. Try again later."
        else:
            detail = f"Google Calendar API returned HTTP {status_code}: {exc.reason}"
        return {"connected": True, "success": False, "error": detail}
    except psycopg.Error:
        logger.exception("Database error while managing Google Calendar credentials for user_id=%s", user_id)
        return {"connected": False, "success": False, "error": "Database error while loading or updating Google Calendar credentials."}
    except Exception as exc:
        logger.exception("Google Calendar event creation failed for user_id=%s", user_id)
        return {
            "success": False,
            "error": f"{type(exc).__name__}: {exc}",
        }

# to read the saved information retrive and show to user 
def google_read_events(user_id, event_data):
    try:

#Google Calendar se events fetch karna.
        service, credentials = get_google_calendar_service(user_id)
        events_result = service.events().list(
            calendarId="primary",
            timeMin=event_data["min_time"],
            timeMax=event_data["max_time"],
            maxResults=event_data["max_results"],
            q=event_data.get("query"),
            singleEvents=True,
            orderBy="startTime"
        ).execute()           

#events ko extract karke return
        items = events_result.get("items", [])

        return {
            "success": True,
            "events": [
                {
                    "id": event["id"],
                    "summary": event.get("summary", "No title"),
                    "start": event.get("start", {}),
                    "end": event.get("end", {}),
                    "link": event.get("htmlLink")
                }
                for event in items
            ]
        }


    except Exception as error:
        logger.exception("Google Calendar read events failed")

        return {
            "success": False,
            "message": str(error)
        }       



#update events
def google_update_event(user_id, event_id, event_data):
    try:
        service, credentials = get_google_calendar_service(user_id)

        updated_event = service.events().patch(
            calendarId="primary",
            eventId=event_id,
            body=event_data
        ).execute()

        return {
            "success": True,
            "message": "Event updated successfully.",
            "event": {
                "id": updated_event["id"],
                "summary": updated_event.get("summary"),
                "start": updated_event.get("start"),
                "end": updated_event.get("end"),
                "link": updated_event.get("htmlLink")
            }
        }

    except Exception as error:
        logger.exception("Google Calendar update event failed")

        return {
            "success": False,
            "message": str(error)
        }

def google_delete_event(user_id, event_id):
    try:
        service, credentials = get_google_calendar_service(user_id)
        service.events().delete(
            calendarId="primary",
            eventId=event_id
        ).execute()

        return {
            "success": True,
            "message": "Event deleted successfully."
        }

    except Exception as error:
        logger.exception("Google Calendar delete event failed")

        return {
            "success": False,
            "message": str(error)
        }