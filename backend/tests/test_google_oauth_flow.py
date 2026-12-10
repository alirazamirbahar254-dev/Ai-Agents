import os
import unittest
import importlib
from unittest.mock import MagicMock, patch

from starlette.requests import Request
from starlette.responses import Response

os.environ.setdefault("JWT_SECRET", "test-secret")

import google.google_router as google_router


class GoogleOAuthFlowTests(unittest.TestCase):
    def test_login_returns_authorization_url_and_oauth_cookies(self):
        with patch.object(
            google_router,
            "google_login",
            return_value=("https://accounts.google.com/o/oauth2/auth", "state-123"),
        ), patch.object(
            google_router,
            "create_access_token",
            return_value="oauth-jwt",
        ):
            response = google_router.login({"user_id": 2})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            __import__("json").loads(response.body),
            {"authorization_url": "https://accounts.google.com/o/oauth2/auth"},
        )
        cookie_headers = response.headers.getlist("set-cookie")
        self.assertTrue(any("oauth_state=state-123" in value for value in cookie_headers))
        self.assertTrue(any("oauth_user=oauth-jwt" in value for value in cookie_headers))

    def test_callback_saves_credentials_and_redirects_to_frontend(self):
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/google/callback",
            "headers": [(b"cookie", b"oauth_state=state-123; oauth_user=oauth-jwt")],
            "query_string": b"",
            "server": ("localhost", 8000),
            "client": ("127.0.0.1", 1234),
            "scheme": "http",
        }
        request = Request(scope)
        response = Response()
        credentials = MagicMock(token="access-token", refresh_token="refresh-token", expiry=None)

        with patch.object(
            google_router,
            "verify_token",
            return_value={"user_id": 2, "oauth_state": "state-123"},
        ), patch.object(
            google_router,
            "google_callback",
            return_value=credentials,
        ), patch.object(
            google_router,
            "save_google_tokens",
        ) as save_tokens:
            result = google_router.callback("code", "state-123", request, response)

        save_tokens.assert_called_once_with(2, credentials)
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result.headers["location"], "http://localhost:5173/")

    def test_status_reports_disconnected_user(self):
        with patch(
            "google.google_db.is_google_connected",
            return_value=False,
        ):
            result = google_router.status({"user_id": 2})

        self.assertFalse(result["connected"])
        self.assertIn("redirect_uri", result)
        self.assertIn("oauth_environment", result)

    def test_redirect_uri_selection_is_environment_specific(self):
        with patch.dict(os.environ, {
            "GOOGLE_ENVIRONMENT": "local",
            "GOOGLE_REDIRECT_URI_LOCAL": "http://localhost:8000/google/callback",
            "GOOGLE_REDIRECT_URI_PRODUCTION": "https://ai-agent-wine-nine.vercel.app/google/callback",
        }, clear=False):
            import config
            config = importlib.reload(config)
            self.assertEqual(config.GOOGLE_ENVIRONMENT, "local")
            self.assertEqual(config.GOOGLE_REDIRECT_URI, "http://localhost:8000/google/callback")

        with patch.dict(os.environ, {
            "GOOGLE_ENVIRONMENT": "production",
            "GOOGLE_REDIRECT_URI_LOCAL": "http://localhost:8000/google/callback",
            "GOOGLE_REDIRECT_URI_PRODUCTION": "https://ai-agent-wine-nine.vercel.app/google/callback",
        }, clear=False):
            import config
            config = importlib.reload(config)
            self.assertEqual(config.GOOGLE_ENVIRONMENT, "production")
            self.assertEqual(config.GOOGLE_REDIRECT_URI, "https://ai-agent-wine-nine.vercel.app/google/callback")

        with patch.dict(os.environ, {
            "GOOGLE_ENVIRONMENT": "local",
            "GOOGLE_REDIRECT_URI_LOCAL": "http://localhost:8000/google/callback",
            "GOOGLE_REDIRECT_URI_PRODUCTION": "https://ai-agent-wine-nine.vercel.app/google/callback",
        }, clear=False):
            import config
            importlib.reload(config)

    def test_authorization_and_exchange_use_selected_uri(self):
        import google.google_oauth as google_oauth

        for environment, expected_uri in (
            ("local", "http://localhost:8000/google/callback"),
            ("production", "https://ai-agent-wine-nine.vercel.app/google/callback"),
        ):
            with patch.dict(os.environ, {
                "GOOGLE_ENVIRONMENT": environment,
                "GOOGLE_CLIENT_ID": "test-client",
                "GOOGLE_CLIENT_SECRET": "test-secret",
                "GOOGLE_REDIRECT_URI_LOCAL": "http://localhost:8000/google/callback",
                "GOOGLE_REDIRECT_URI_PRODUCTION": "https://ai-agent-wine-nine.vercel.app/google/callback",
            }, clear=False):
                import config
                importlib.reload(config)
                importlib.reload(google_oauth)

                flow = MagicMock()
                flow.authorization_url.return_value = ("https://accounts.google.com/o/oauth2/auth", "state")
                credentials = MagicMock(token="access-token")
                flow.credentials = credentials

                with patch.object(
                    google_oauth.Flow,
                    "from_client_config",
                    return_value=flow,
                ):
                    google_oauth.google_login()
                    google_oauth.google_callback("code", "state")

                self.assertEqual(flow.redirect_uri, expected_uri)
                flow.fetch_token.assert_called_once_with(code="code")


if __name__ == "__main__":
    unittest.main()
