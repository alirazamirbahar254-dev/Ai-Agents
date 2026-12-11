import os
import unittest
import importlib
from unittest.mock import MagicMock, patch

from fastapi import FastAPI, HTTPException
from starlette.requests import Request
from starlette.testclient import TestClient
from oauthlib.oauth2.rfc6749.errors import InvalidGrantError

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
            request = Request({
                "type": "http",
                "method": "GET",
                "path": "/google/login",
                "headers": [],
                "server": ("localhost", 8000),
                "client": ("127.0.0.1", 1234),
                "scheme": "http",
            })
            response = google_router.login(request, {"user_id": 2})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            __import__("json").loads(response.body),
            {"authorization_url": "https://accounts.google.com/o/oauth2/auth"},
        )
        cookie_headers = response.headers.getlist("set-cookie")
        self.assertTrue(any("oauth_state=state-123" in value for value in cookie_headers))
        self.assertTrue(any("oauth_user=oauth-jwt" in value for value in cookie_headers))

    def test_local_browser_flow_sends_host_only_state_cookie_to_callback(self):
        local_redirect_uri = "http://localhost:8000/google/callback"
        with patch.dict(os.environ, {
            "GOOGLE_ENVIRONMENT": "local",
            "GOOGLE_REDIRECT_URI_LOCAL": local_redirect_uri,
            "COOKIE_SECURE": "false",
        }, clear=False):
            import config
            config = importlib.reload(config)
            self.assertEqual(config.GOOGLE_REDIRECT_URI, local_redirect_uri)

            app = FastAPI()
            app.include_router(google_router.router)
            app.dependency_overrides[google_router.get_current_user] = lambda: {"user_id": 2}
            credentials = MagicMock(token="access-token", refresh_token="refresh-token", expiry=None)

            with patch.object(
                google_router,
                "google_login",
                return_value=("https://accounts.google.com/o/oauth2/auth", "state-123"),
            ), patch.object(
                google_router,
                "create_access_token",
                return_value="oauth-jwt",
            ), patch.object(
                google_router,
                "verify_token",
                return_value={"user_id": 2, "oauth_state": "state-123"},
            ), patch.object(
                google_router,
                "google_callback",
                return_value=credentials,
            ) as google_exchange, patch.object(
                google_router,
                "save_google_tokens",
            ) as save_tokens:
                with self.assertLogs("google.google_router", level="INFO") as diagnostics:
                    with TestClient(app, base_url="http://localhost:8000") as client:
                        login_response = client.get("/google/login")
                        self.assertEqual(login_response.status_code, 200)

                        state_cookie_header = next(
                            value for value in login_response.headers.get_list("set-cookie")
                            if value.startswith("oauth_state=")
                        )
                        self.assertIn("Path=/", state_cookie_header)
                        self.assertNotIn("Domain=", state_cookie_header)
                        self.assertIn("SameSite=lax", state_cookie_header)
                        self.assertNotIn("; Secure", state_cookie_header)
                        self.assertIn("oauth_state", client.cookies)

                        mismatched_host_response = client.get(
                            "http://127.0.0.1:8000/google/callback?code=code&state=state-123",
                            follow_redirects=False,
                        )
                        self.assertEqual(mismatched_host_response.status_code, 400)
                        self.assertEqual(mismatched_host_response.json()["detail"], "Invalid state token")

                        callback_response = client.get(
                            f"{config.GOOGLE_REDIRECT_URI}?code=code&state=state-123",
                            follow_redirects=False,
                        )
                        self.assertEqual(callback_response.status_code, 302)
                        deletion_headers = callback_response.headers.get_list("set-cookie")
                        self.assertTrue(any(
                            header.startswith("oauth_state=") and "Max-Age=0" in header
                            for header in deletion_headers
                        ))
                        self.assertNotIn("oauth_state", client.cookies)

                        replay_response = client.get(
                            f"{config.GOOGLE_REDIRECT_URI}?code=code&state=state-123",
                            follow_redirects=False,
                        )
                        self.assertEqual(replay_response.status_code, 400)
                        self.assertEqual(replay_response.json()["detail"], "Invalid state token")
                        google_exchange.assert_called_once_with("code", "state-123")
                        save_tokens.assert_called_once_with(2, credentials)

                diagnostic_output = "\n".join(diagnostics.output)
                self.assertIn(
                    "api_host=localhost redirect_host=localhost oauth_state_cookie_set=True "
                    "domain=host-only path=/ samesite=lax secure=False",
                    diagnostic_output,
                )
                self.assertIn(
                    "host=127.0.0.1 oauth_state_cookie_present=False state_matches=False",
                    diagnostic_output,
                )
                self.assertIn(
                    "host=localhost oauth_state_cookie_present=True state_matches=True",
                    diagnostic_output,
                )
                self.assertNotIn("state-123", diagnostic_output)
                self.assertNotIn("oauth-jwt", diagnostic_output)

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
            result = google_router.callback("code", "state-123", request)

        save_tokens.assert_called_once_with(2, credentials)
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result.headers["location"], "http://localhost:5173/")
        self.assertTrue(any(
            value.startswith("oauth_state=") and "Max-Age=0" in value
            for value in result.headers.getlist("set-cookie")
        ))

    def test_invalid_grant_is_reported_as_bad_request_without_sensitive_logging(self):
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

        with patch.object(
            google_router,
            "verify_token",
            return_value={"user_id": 2, "oauth_state": "state-123"},
        ), patch.object(
            google_router,
            "google_callback",
            side_effect=InvalidGrantError(description="Code was already redeemed"),
        ) as exchange, self.assertLogs("google.google_router", level="WARNING") as diagnostics:
            with self.assertRaises(HTTPException) as error:
                google_router.callback("authorization-code", "state-123", request)

        self.assertEqual(error.exception.status_code, 400)
        self.assertIn("already used", error.exception.detail)
        exchange.assert_called_once_with("authorization-code", "state-123")
        log_output = "\n".join(diagnostics.output)
        self.assertIn("provider_reason=authorization_code_replayed", log_output)
        self.assertNotIn("authorization-code", log_output)
        self.assertNotIn("state-123", log_output)
        self.assertNotIn("oauth-jwt", log_output)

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
            "GOOGLE_REDIRECT_URI_PRODUCTION": "https://ai-agents-inky-mu.vercel.app/google/callback",
        }, clear=False):
            import config
            config = importlib.reload(config)
            self.assertEqual(config.GOOGLE_ENVIRONMENT, "local")
            self.assertEqual(config.GOOGLE_REDIRECT_URI, "http://localhost:8000/google/callback")

        with patch.dict(os.environ, {
            "GOOGLE_ENVIRONMENT": "production",
            "GOOGLE_REDIRECT_URI_LOCAL": "http://localhost:8000/google/callback",
            "GOOGLE_REDIRECT_URI_PRODUCTION": "https://ai-agents-inky-mu.vercel.app/google/callback",
        }, clear=False):
            import config
            config = importlib.reload(config)
            self.assertEqual(config.GOOGLE_ENVIRONMENT, "production")
            self.assertEqual(config.GOOGLE_REDIRECT_URI, "https://ai-agents-inky-mu.vercel.app/google/callback")

        with patch.dict(os.environ, {
            "GOOGLE_ENVIRONMENT": "local",
            "GOOGLE_REDIRECT_URI_LOCAL": "http://localhost:8000/google/callback",
            "GOOGLE_REDIRECT_URI_PRODUCTION": "https://ai-agents-inky-mu.vercel.app/google/callback",
        }, clear=False):
            import config
            importlib.reload(config)

    def test_authorization_and_exchange_use_selected_uri(self):
        import google.google_oauth as google_oauth

        for environment, expected_uri in (
            ("local", "http://localhost:8000/google/callback"),
            ("production", "https://ai-agents-inky-mu.vercel.app/google/callback"),
        ):
            with patch.dict(os.environ, {
                "GOOGLE_ENVIRONMENT": environment,
                "GOOGLE_CLIENT_ID": "test-client",
                "GOOGLE_CLIENT_SECRET": "test-secret",
                "GOOGLE_REDIRECT_URI_LOCAL": "http://localhost:8000/google/callback",
                "GOOGLE_REDIRECT_URI_PRODUCTION": "https://ai-agents-inky-mu.vercel.app/google/callback",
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
