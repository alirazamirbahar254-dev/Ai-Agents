import os
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from googleapiclient.errors import HttpError
from httplib2 import Response

os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-client")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "test-secret")
os.environ.setdefault("GOOGLE_REDIRECT_URI", "http://localhost:8000/google/callback")

from google import google_db
from google import calenderAPI


class GoogleCalendarIntegrationTests(unittest.TestCase):
    def test_save_google_tokens_targets_authenticated_user_and_preserves_refresh(self):
        connection = MagicMock()
        cursor = MagicMock()
        cursor.rowcount = 1
        cursor.fetchone.return_value = ("existing-refresh",)
        connection.cursor.return_value.__enter__.return_value = cursor

        credentials = MagicMock()
        credentials.token = "new-access"
        credentials.refresh_token = None
        credentials.expiry = datetime.now(timezone.utc) + timedelta(hours=1)

        with patch.object(google_db.pool, "connection") as pool_connection:
            pool_connection.return_value.__enter__.return_value = connection
            google_db.save_google_tokens(42, credentials)

        update_call = cursor.execute.call_args_list[0]
        self.assertIn("WHERE id = %s", update_call.args[0])
        self.assertEqual(update_call.args[1][-1], 42)
        self.assertIsNotNone(update_call.args[1][2])

    def test_refresh_persists_new_access_expiry_and_preserves_refresh(self):
        credentials = MagicMock()
        credentials.expired = True
        credentials.refresh_token = "refresh-42"
        credentials.token = "old-access"
        credentials.expiry = datetime.now(timezone.utc) - timedelta(minutes=1)

        def refresh(request):
            credentials.token = "new-access"
            credentials.expiry = datetime.now(timezone.utc) + timedelta(hours=1)

        credentials.refresh.side_effect = refresh
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor

        with patch.object(google_db, "Request", return_value=object()), patch.object(
            google_db.pool, "connection"
        ) as pool_connection:
            pool_connection.return_value.__enter__.return_value = connection
            result = google_db.refresh_google_token(credentials, 42)

        self.assertIs(result, credentials)
        credentials.refresh.assert_called_once()
        update_sql = cursor.execute.call_args.args[0]
        self.assertIn("google_refresh_token = COALESCE", update_sql)
        self.assertEqual(cursor.execute.call_args.args[1][-1], 42)

    def test_missing_refresh_token_is_reported_before_refresh(self):
        credentials = MagicMock()
        credentials.expired = True
        credentials.refresh_token = None

        with self.assertRaises(google_db.GoogleTokenMissingError) as error:
            google_db.refresh_google_token(credentials, 42)

        self.assertIn("reconnect Google Calendar", str(error.exception))

    def test_occupied_time_does_not_insert_event(self):
        stored = (
            "access",
            "refresh",
            datetime.now(timezone.utc) + timedelta(hours=1),
        )
        credentials = MagicMock()
        credentials.expired = False
        credentials.refresh_token = "refresh"
        credentials.token = "access"

        service = MagicMock()
        service.freebusy().query().execute.return_value = {
            "calendars": {
                "primary": {
                    "busy": [{
                        "start": "2026-12-12T10:00:00+05:00",
                        "end": "2026-12-12T11:00:00+05:00",
                    }]
                }
            }
        }

        with patch.object(calenderAPI, "get_google_credentials", return_value=stored), patch.object(
            calenderAPI, "refresh_google_token", return_value=credentials
        ), patch.object(calenderAPI, "build", return_value=service):
            result = calenderAPI.google_create_event(42, {
                "title": "Team meeting",
                "date": "2026-12-12",
                "time": "10:30",
                "duration": 60,
            })

        self.assertTrue(result["occupied"])
        self.assertIn("suggested_alternatives", result)
        service.events().insert.assert_not_called()

    def test_insufficient_calendar_permissions_request_reconnection(self):
        stored = (
            "access",
            "refresh",
            datetime.now(timezone.utc) + timedelta(hours=1),
        )
        credentials = MagicMock()
        credentials.expired = False
        credentials.refresh_token = "refresh"

        service = MagicMock()
        permission_error = HttpError(
            Response({"status": "403"}),
            json.dumps({
                "error": {
                    "code": 403,
                    "message": "Insufficient Permission",
                    "errors": [{
                        "domain": "global",
                        "reason": "insufficientPermissions",
                        "message": "Insufficient Permission",
                    }],
                },
            }).encode(),
        )
        service.freebusy.return_value.query.return_value.execute.side_effect = permission_error

        with patch.object(calenderAPI, "get_google_credentials", return_value=stored), patch.object(
            calenderAPI, "refresh_google_token", return_value=credentials
        ), patch.object(calenderAPI, "build", return_value=service):
            result = calenderAPI.google_create_event(42, {
                "title": "Permission test",
                "date": "2026-12-12",
                "time": "18:00",
                "duration": 15,
            })

        self.assertFalse(result["success"])
        self.assertIn("Reconnect Google Calendar", result["error"])
        self.assertIn("availability permission", result["error"])
        service.events().insert.assert_not_called()


if __name__ == "__main__":
    unittest.main()
