from database.db import pool
from google.auth.transport.requests import Request
from google.auth.exceptions import RefreshError
import logging
from datetime import timezone

logger = logging.getLogger(__name__)


class GoogleRefreshError(RuntimeError):
    pass


class GoogleTokenMissingError(RuntimeError):
    pass


def _expiry_for_db(expiry):
    if expiry is None:
        return None
    if expiry.tzinfo is not None:
        return expiry.astimezone(timezone.utc).replace(tzinfo=None)
    return expiry


def save_google_tokens(user_id, credentials):
    with pool.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                UPDATE users
                SET google_access_token = %s,
                    google_refresh_token = COALESCE(%s, google_refresh_token),
                    google_token_expiry = %s
                WHERE id = %s
            """, (
                credentials.token,
                credentials.refresh_token,
                _expiry_for_db(credentials.expiry),
                user_id
            ))
            if cursor.rowcount != 1:
                conn.rollback()
                raise ValueError(f"Cannot save Google tokens: user id {user_id} does not exist")

            cursor.execute("""
                SELECT google_refresh_token
                FROM users
                WHERE id = %s
            """, (user_id,))
            refresh_row = cursor.fetchone()
            if not credentials.token or not (refresh_row and refresh_row[0]):
                conn.rollback()
                raise RuntimeError(
                    f"Google OAuth did not provide both an access token and refresh token for user_id={user_id}"
                )

            conn.commit()
            logger.info(
                "Saved Google credentials for user_id=%s: access=%s refresh=%s expiry=%s",
                user_id,
                bool(credentials.token),
                bool(credentials.refresh_token),
                credentials.expiry,
            )


def refresh_google_token(credentials, user_id, force=False):
    if (credentials.expired or force) and not credentials.refresh_token:
        raise GoogleTokenMissingError(
            f"Google refresh token is missing for user_id={user_id}; reconnect Google Calendar"
        )

    if credentials.expired or force:
        try:
            credentials.refresh(Request())
        except RefreshError:
            with pool.connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        UPDATE users
                        SET google_access_token = NULL,
                            google_refresh_token = NULL,
                            google_token_expiry = NULL
                        WHERE id = %s
                    """, (user_id,))
                    conn.commit()
            logger.exception("Google refresh token is invalid or revoked for user_id=%s", user_id)
            raise GoogleRefreshError(
                f"Google refresh token is invalid or revoked for user_id={user_id}; reconnect Google Calendar"
            )
        except Exception as exc:
            logger.exception("Google access token refresh failed for user_id=%s", user_id)
            raise GoogleRefreshError(
                f"Google access token refresh failed: {type(exc).__name__}: {exc}"
            ) from exc

        with pool.connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE users
                    SET google_access_token = %s,
                        google_refresh_token = COALESCE(%s, google_refresh_token),
                        google_token_expiry = %s
                    WHERE id = %s
                """, (
                    credentials.token,
                    credentials.refresh_token,
                    _expiry_for_db(credentials.expiry),
                    user_id,
                ))
                conn.commit()
    return credentials


def get_google_credentials(user_id):
    with pool.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT google_access_token,
                       google_refresh_token,
                       google_token_expiry
                FROM users
                WHERE id = %s
            """, (user_id,))

            result = cursor.fetchone()
            logger.info(
                "Google credential lookup for user_id=%s: access=%s refresh=%s expiry=%s",
                user_id,
                bool(result and result[0]),
                bool(result and result[1]),
                result[2] if result else None,
            )
            return result


def is_google_connected(user_id):
    credentials = get_google_credentials(user_id)
    if not credentials:
        return False
    access_token, refresh_token, _ = credentials
    return bool(access_token or refresh_token)