
from google.google_db import (
    get_google_credentials,
    refresh_google_token,
    GoogleRefreshError,
    GoogleTokenMissingError,
)
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from config import GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET

def get_google_calendar_service(user_id):
    stored_credentials = get_google_credentials(user_id)

    if not stored_credentials:
        raise GoogleTokenMissingError("Google Calendar is not connected.")

    access_token, refresh_token, expiry = stored_credentials

    if not access_token and not refresh_token:
        raise GoogleTokenMissingError("Google tokens are missing.")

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

    return service, credentials