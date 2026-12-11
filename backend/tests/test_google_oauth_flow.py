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
    def setUp(self):
        self.original_google_environment = os.environ.get("GOOGLE_ENVIRONMENT")
        os.environ["GOOGLE_ENVIRONMENT"] = "local"
        import config
        importlib.reload(config)

    def tearDown(self):
        if self.original_google_environment is None:
            os.environ.pop("GOOGLE_ENVIRONMENT", None)
        else:
            os.environ["GOOGLE_ENVIRONMENT"] = self.original_google_environment
        import config
        importlib.reload(config)

    def test_login_returns_authorization_url_and_oauth_cookies(self):
        with patch.object(
            google_router,
            "google_login",
            return_value=("https://accounts.google.com/o/oauth2/auth", "state-123", "pkce-verifier"),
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
        verifier_cookie = next(
            value for value in cookie_headers if value.startswith("oauth_code_verifier=")
        )
        self.assertIn("HttpOnly", verifier_cookie)
        self.assertIn("Path=/", verifier_cookie)
        self.assertIn("SameSite=lax", verifier_cookie)
        self.assertIn("Max-Age=600", verifier_cookie)
        self.assertNotIn("Domain=", verifier_cookie)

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
                return_value=("https://accounts.google.com/o/oauth2/auth", "state-123", "pkce-verifier"),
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
                        production_login_response = client.post(
                            "/google/login",
                            data={"access_token": "frontend-jwt"},
                        )
                        self.assertEqual(production_login_response.status_code, 404)

                        state_cookie_header = next(
                            value for value in login_response.headers.get_list("set-cookie")
                            if value.startswith("oauth_state=")
                        )
                        self.assertIn("Path=/", state_cookie_header)
                        self.assertNotIn("Domain=", state_cookie_header)
                        self.assertIn("SameSite=lax", state_cookie_header)
                        self.assertNotIn("; Secure", state_cookie_header)
                        self.assertIn("oauth_state", client.cookies)
                        self.assertIn("oauth_code_verifier", client.cookies)
                        verifier_cookie_header = next(
                            value for value in login_response.headers.get_list("set-cookie")
                            if value.startswith("oauth_code_verifier=")
                        )
                        self.assertIn("Path=/", verifier_cookie_header)
                        self.assertNotIn("Domain=", verifier_cookie_header)
                        self.assertIn("SameSite=lax", verifier_cookie_header)
                        self.assertNotIn("; Secure", verifier_cookie_header)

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
                        self.assertTrue(any(
                            header.startswith("oauth_code_verifier=") and "Max-Age=0" in header
                            for header in deletion_headers
                        ))
                        self.assertNotIn("oauth_state", client.cookies)
                        self.assertNotIn("oauth_code_verifier", client.cookies)

                        replay_response = client.get(
                            f"{config.GOOGLE_REDIRECT_URI}?code=code&state=state-123",
                            follow_redirects=False,
                        )
                        self.assertEqual(replay_response.status_code, 400)
                        self.assertEqual(replay_response.json()["detail"], "Invalid state token")
                        google_exchange.assert_called_once_with("code", "state-123", "pkce-verifier")
                        save_tokens.assert_called_once_with(2, credentials)

                diagnostic_output = "\n".join(diagnostics.output)
                self.assertIn(
                    "api_host=localhost redirect_host=localhost oauth_state_cookie_set=True "
                    "oauth_user_cookie_set=True oauth_code_verifier_cookie_set=True",
                    diagnostic_output,
                )
                self.assertIn(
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

    def test_production_top_level_flow_sets_and_verifies_secure_cookies(self):
        frontend_url = "https://frontend.example.com"
        api_url = "https://api.example.com"
        redirect_uri = f"{api_url}/google/callback"

        with patch.dict(os.environ, {
            "GOOGLE_ENVIRONMENT": "production",
            "GOOGLE_REDIRECT_URI_PRODUCTION": redirect_uri,
            "FRONTEND_URL": frontend_url,
            "COOKIE_SECURE": "false",
        }, clear=False):
            import config
            config = importlib.reload(config)
            self.assertEqual(config.GOOGLE_REDIRECT_URI, redirect_uri)

            app = FastAPI()
            app.include_router(google_router.router)
            app.dependency_overrides[google_router.get_current_user] = lambda: {"user_id": 2}
            credentials = MagicMock(token="access-token", refresh_token="refresh-token", expiry=None)
            frontend_access_token = google_router.create_access_token({"user_id": 2})

            with patch.object(
                google_router,
                "google_login",
                return_value=("https://accounts.google.com/o/oauth2/auth", "state-123", "pkce-verifier"),
            ), patch.object(
                google_router,
                "google_callback",
                return_value=credentials,
            ) as google_exchange, patch.object(
                google_router,
                "save_google_tokens",
            ) as save_tokens:
                with self.assertLogs("google.google_router", level="INFO") as diagnostics:
                    with TestClient(app, base_url=api_url) as client:
                        login_response = client.post(
                            "/google/login",
                            data={"access_token": frontend_access_token},
                            follow_redirects=False,
                        )
                        self.assertEqual(login_response.status_code, 303)
                        self.assertEqual(
                            login_response.headers["location"],
                            "https://accounts.google.com/o/oauth2/auth",
                        )

                        cookie_names = google_router._oauth_cookie_names("state-123")

                        for cookie_name in cookie_names:
                            cookie_header = next(
                                value for value in login_response.headers.get_list("set-cookie")
                                if value.startswith(f"{cookie_name}=")
                            )
                            self.assertIn("HttpOnly", cookie_header)
                            self.assertIn("Secure", cookie_header)
                            self.assertIn("SameSite=none", cookie_header)
                            self.assertIn("Path=/", cookie_header)
                            self.assertNotIn("Domain=", cookie_header)
                            self.assertIn(cookie_name, client.cookies)

                        callback_response = client.get(
                            f"{redirect_uri}?code=code&state=state-123",
                            follow_redirects=False,
                        )

                self.assertEqual(callback_response.status_code, 302)
                self.assertEqual(callback_response.headers["location"], f"{frontend_url}/")
                google_exchange.assert_called_once_with("code", "state-123", "pkce-verifier")
                save_tokens.assert_called_once_with(2, credentials)
                self.assertTrue(all(
                    "Secure" in value and "SameSite=none" in value
                    for value in callback_response.headers.get_list("set-cookie")
                ))
                self.assertTrue(all(
                    any(value.startswith(f"{name}=") and "Max-Age=0" in value
                        for value in callback_response.headers.get_list("set-cookie"))
                    for name in cookie_names
                ))
                diagnostic_output = "\n".join(diagnostics.output)
                self.assertIn(
                    "oauth_user_cookie_present=True oauth_user_signature_valid=True "
                    "oauth_user_state_matches=True",
                    diagnostic_output,
                )
                self.assertNotIn(frontend_access_token, diagnostic_output)
                self.assertNotIn("state-123", diagnostic_output)

        import config
        importlib.reload(config)

    def test_production_oauth_cookie_names_isolate_concurrent_login_attempts(self):
        frontend_url = "https://frontend.example.com"
        api_url = "https://api.example.com"
        redirect_uri = f"{api_url}/google/callback"

        with patch.dict(os.environ, {
            "GOOGLE_ENVIRONMENT": "production",
            "GOOGLE_REDIRECT_URI_PRODUCTION": redirect_uri,
            "FRONTEND_URL": frontend_url,
        }, clear=False):
            import config
            config = importlib.reload(config)

            app = FastAPI()
            app.include_router(google_router.router)
            credentials = MagicMock(token="access-token", refresh_token="refresh-token", expiry=None)
            verify_payloads = {
                "frontend-jwt-1": {"user_id": 2},
                "frontend-jwt-2": {"user_id": 2},
                "oauth-jwt-1": {"user_id": 2, "oauth_state": "state-one"},
                "oauth-jwt-2": {"user_id": 2, "oauth_state": "state-two"},
            }

            with patch.object(
                google_router,
                "google_login",
                side_effect=[
                    ("https://accounts.google.com/first", "state-one", "verifier-one"),
                    ("https://accounts.google.com/second", "state-two", "verifier-two"),
                ],
            ), patch.object(
                google_router,
                "create_access_token",
                side_effect=["oauth-jwt-1", "oauth-jwt-2"],
            ), patch.object(
                google_router,
                "verify_token",
                side_effect=verify_payloads.get,
            ), patch.object(
                google_router,
                "google_callback",
                return_value=credentials,
            ) as google_exchange, patch.object(
                google_router,
                "save_google_tokens",
            ) as save_tokens:
                with TestClient(app, base_url=api_url) as client:
                    first_login = client.post(
                        "/google/login",
                        data={"access_token": "frontend-jwt-1"},
                        follow_redirects=False,
                    )
                    second_login = client.post(
                        "/google/login",
                        data={"access_token": "frontend-jwt-2"},
                        follow_redirects=False,
                    )
                    self.assertEqual(first_login.status_code, 303)
                    self.assertEqual(second_login.status_code, 303)

                    first_cookie_names = google_router._oauth_cookie_names("state-one")
                    second_cookie_names = google_router._oauth_cookie_names("state-two")
                    self.assertTrue(set(first_cookie_names).isdisjoint(second_cookie_names))
                    self.assertTrue(all(name in client.cookies for name in first_cookie_names))
                    self.assertTrue(all(name in client.cookies for name in second_cookie_names))

                    second_callback = client.get(
                        f"{redirect_uri}?code=code-two&state=state-two",
                        follow_redirects=False,
                    )
                    self.assertEqual(second_callback.status_code, 302)
                    self.assertTrue(all(name in client.cookies for name in first_cookie_names))
                    self.assertTrue(all(name not in client.cookies for name in second_cookie_names))

                    first_callback = client.get(
                        f"{redirect_uri}?code=code-one&state=state-one",
                        follow_redirects=False,
                    )
                    self.assertEqual(first_callback.status_code, 302)
                    self.assertTrue(all(name not in client.cookies for name in first_cookie_names))

            self.assertEqual(google_exchange.call_count, 2)
            self.assertEqual(save_tokens.call_count, 2)

        import config
        importlib.reload(config)

    def test_callback_saves_credentials_and_redirects_to_frontend(self):
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/google/callback",
            "headers": [(
                b"cookie",
                b"oauth_state=state-123; oauth_user=oauth-jwt; oauth_code_verifier=pkce-verifier",
            )],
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
        ) as google_exchange, patch.object(
            google_router,
            "save_google_tokens",
        ) as save_tokens:
            result = google_router.callback("code", "state-123", request)

        save_tokens.assert_called_once_with(2, credentials)
        google_exchange.assert_called_once_with("code", "state-123", "pkce-verifier")
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result.headers["location"], "http://localhost:5173/")
        self.assertTrue(any(
            value.startswith("oauth_state=") and "Max-Age=0" in value
            for value in result.headers.getlist("set-cookie")
        ))
        self.assertTrue(any(
            value.startswith("oauth_code_verifier=") and "Max-Age=0" in value
            for value in result.headers.getlist("set-cookie")
        ))

    def test_callback_rejects_missing_pkce_verifier_without_exchanging_code(self):
        request = Request({
            "type": "http",
            "method": "GET",
            "path": "/google/callback",
            "headers": [(b"cookie", b"oauth_state=state-123; oauth_user=oauth-jwt")],
            "query_string": b"",
            "server": ("localhost", 8000),
            "client": ("127.0.0.1", 1234),
            "scheme": "http",
        })

        with patch.object(
            google_router,
            "verify_token",
            return_value={"user_id": 2, "oauth_state": "state-123"},
        ), patch.object(google_router, "google_callback") as exchange:
            with self.assertRaises(HTTPException) as error:
                google_router.callback("code", "state-123", request)

        self.assertEqual(error.exception.status_code, 400)
        self.assertIn("code verifier is missing", error.exception.detail)
        exchange.assert_not_called()

    def test_callback_preserves_existing_tokens_when_new_scope_is_not_granted(self):
        request = Request({
            "type": "http",
            "method": "GET",
            "path": "/google/callback",
            "headers": [(
                b"cookie",
                b"oauth_state=state-123; oauth_user=oauth-jwt; oauth_code_verifier=pkce-verifier",
            )],
            "query_string": b"",
            "server": ("localhost", 8000),
            "client": ("127.0.0.1", 1234),
            "scheme": "http",
        })

        with patch.object(
            google_router,
            "verify_token",
            return_value={"user_id": 2, "oauth_state": "state-123"},
        ), patch.object(
            google_router,
            "google_callback",
            side_effect=google_router.GoogleOAuthPermissionError("required scope missing"),
        ), patch.object(google_router, "save_google_tokens") as save_tokens:
            with self.assertRaises(HTTPException) as error:
                google_router.callback("code", "state-123", request)

        self.assertEqual(error.exception.status_code, 400)
        save_tokens.assert_not_called()

    def test_invalid_grant_is_reported_as_bad_request_without_sensitive_logging(self):
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/google/callback",
            "headers": [(
                b"cookie",
                b"oauth_state=state-123; oauth_user=oauth-jwt; oauth_code_verifier=pkce-verifier",
            )],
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
        exchange.assert_called_once_with("authorization-code", "state-123", "pkce-verifier")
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
                flow.code_verifier = "pkce-verifier"
                flow.authorization_url.return_value = ("https://accounts.google.com/o/oauth2/auth", "state")
                credentials = MagicMock(token="access-token")
                credentials.refresh_token = "refresh-token"
                credentials.granted_scopes = " ".join([
                    "https://www.googleapis.com/auth/calendar.events",
                    "https://www.googleapis.com/auth/calendar.freebusy",
                ])
                flow.credentials = credentials

                with patch.object(
                    google_oauth.Flow,
                    "from_client_config",
                    return_value=flow,
                ) as flow_factory:
                    google_oauth.google_login()
                    google_oauth.google_callback("code", "state", "pkce-verifier")

                self.assertEqual(flow.redirect_uri, expected_uri)
                flow.fetch_token.assert_called_once_with(code="code")
                callback_call = flow_factory.call_args
                self.assertEqual(callback_call.kwargs["code_verifier"], "pkce-verifier")
                self.assertFalse(callback_call.kwargs["autogenerate_code_verifier"])
                expected_scopes = [
                    "https://www.googleapis.com/auth/calendar.events",
                    "https://www.googleapis.com/auth/calendar.freebusy",
                ]
                self.assertEqual(
                    [call.kwargs["scopes"] for call in flow_factory.call_args_list],
                    [expected_scopes, expected_scopes],
                )

    def test_callback_rejects_old_or_incomplete_scopes_without_refresh_token(self):
        import google.google_oauth as google_oauth

        flow = MagicMock()
        flow.credentials = MagicMock(
            token="access-token",
            refresh_token="refresh-token",
            granted_scopes=["https://www.googleapis.com/auth/calendar.events"],
        )

        with patch.object(google_oauth.Flow, "from_client_config", return_value=flow):
            with self.assertRaises(google_oauth.GoogleOAuthPermissionError) as error:
                google_oauth.google_callback("code", "state", "pkce-verifier")

        self.assertIn("did not grant all required Calendar permissions", str(error.exception))

    def test_callback_does_not_reuse_old_refresh_token_for_scope_upgrade(self):
        import google.google_oauth as google_oauth

        flow = MagicMock()
        flow.credentials = MagicMock(
            token="access-token",
            refresh_token=None,
            granted_scopes=google_oauth.GOOGLE_SCOPES,
        )

        with patch.object(google_oauth.Flow, "from_client_config", return_value=flow):
            with self.assertRaises(google_oauth.GoogleOAuthPermissionError) as error:
                google_oauth.google_callback("code", "state", "pkce-verifier")

        self.assertIn("did not issue a refresh token", str(error.exception))


if __name__ == "__main__":
    unittest.main()
