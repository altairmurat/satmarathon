import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover
    psycopg = None
    dict_row = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Thread-safe database layer supporting PostgreSQL (DATABASE_URL) and SQLite."""

    def __init__(self, database_url: str = "", sqlite_path: str = "marathon.db"):
        self.database_url = database_url.strip()
        if self.database_url.startswith("postgres://"):
            self.database_url = "postgresql://" + self.database_url[len("postgres://") :]
        self.is_postgres = bool(self.database_url)
        self.sqlite_path = sqlite_path
        self._sqlite_lock = threading.RLock()

        if self.is_postgres and psycopg is None:
            raise RuntimeError(
                "DATABASE_URL is set, but psycopg is not installed. Run: pip install 'psycopg[binary]'"
            )

    @property
    def _ph(self) -> str:
        return "%s" if self.is_postgres else "?"

    def _sql(self, query: str) -> str:
        if self.is_postgres:
            return query.replace("?", "%s")
        return query

    @contextmanager
    def connection(self):
        if self.is_postgres:
            conn = psycopg.connect(
                self.database_url,
                row_factory=dict_row,
                connect_timeout=10,
                prepare_threshold=None,
            )
            try:
                with conn.cursor() as setup_cur:
                    setup_cur.execute("SET lock_timeout = '5s'; SET statement_timeout = '20s';")
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        else:
            with self._sqlite_lock:
                conn = sqlite3.connect(self.sqlite_path, timeout=30.0)
                conn.row_factory = sqlite3.Row
                try:
                    yield conn
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()

    def _fetchone(self, cur) -> Optional[Dict[str, Any]]:
        row = cur.fetchone()
        return dict(row) if row is not None else None

    def _fetchall(self, cur) -> List[Dict[str, Any]]:
        return [dict(r) for r in cur.fetchall()]

    def init_db(self) -> None:
        with self.connection() as conn:
            cur = conn.cursor()
            if self.is_postgres:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        user_id BIGINT PRIMARY KEY,
                        username TEXT,
                        first_name TEXT,
                        last_name TEXT,
                        lang TEXT NOT NULL DEFAULT 'ru',
                        subscribed_verified INTEGER NOT NULL DEFAULT 0,
                        repost_verified INTEGER NOT NULL DEFAULT 0,
                        invite_link TEXT,
                        invite_created_at TEXT,
                        joined_group INTEGER NOT NULL DEFAULT 0,
                        failed_attempts INTEGER NOT NULL DEFAULT 0,
                        manual_review_requested INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS screenshots (
                        id SERIAL PRIMARY KEY,
                        user_id BIGINT NOT NULL REFERENCES users(user_id),
                        telegram_file_id TEXT NOT NULL,
                        file_unique_id TEXT,
                        sha256_hash TEXT NOT NULL,
                        mime_type TEXT NOT NULL,
                        image_b64 TEXT,
                        status TEXT NOT NULL DEFAULT 'pending',
                        ai_verdict_json TEXT,
                        rejection_reason TEXT,
                        retry_count INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        checked_at TEXT
                    )
                    """
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_screenshots_status ON screenshots(status, id)"
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_screenshots_hash ON screenshots(sha256_hash)"
                )
            else:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        user_id INTEGER PRIMARY KEY,
                        username TEXT,
                        first_name TEXT,
                        last_name TEXT,
                        lang TEXT NOT NULL DEFAULT 'ru',
                        subscribed_verified INTEGER NOT NULL DEFAULT 0,
                        repost_verified INTEGER NOT NULL DEFAULT 0,
                        invite_link TEXT,
                        invite_created_at TEXT,
                        joined_group INTEGER NOT NULL DEFAULT 0,
                        failed_attempts INTEGER NOT NULL DEFAULT 0,
                        manual_review_requested INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS screenshots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        telegram_file_id TEXT NOT NULL,
                        file_unique_id TEXT,
                        sha256_hash TEXT NOT NULL,
                        mime_type TEXT NOT NULL,
                        image_b64 TEXT,
                        status TEXT NOT NULL DEFAULT 'pending',
                        ai_verdict_json TEXT,
                        rejection_reason TEXT,
                        retry_count INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        checked_at TEXT
                    )
                    """
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_screenshots_status ON screenshots(status, id)"
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_screenshots_hash ON screenshots(sha256_hash)"
                )
                # Recover stuck 'processing' rows after an unexpected restart
            cur.execute(
                self._sql(
                    "UPDATE screenshots SET status = 'pending' WHERE status = 'processing'"
                )
            )

    def upsert_user(
        self,
        user_id: int,
        username: Optional[str],
        first_name: Optional[str],
        last_name: Optional[str],
        default_lang: str = "ru",
    ) -> Dict[str, Any]:
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(self._sql("SELECT * FROM users WHERE user_id = ?"), (user_id,))
            existing = self._fetchone(cur)
            if existing is None:
                cur.execute(
                    self._sql(
                        """
                        INSERT INTO users (
                            user_id, username, first_name, last_name, lang, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """
                    ),
                    (user_id, username, first_name, last_name, default_lang, now, now),
                )
            else:
                cur.execute(
                    self._sql(
                        """
                        UPDATE users
                        SET username = ?, first_name = ?, last_name = ?, updated_at = ?
                        WHERE user_id = ?
                        """
                    ),
                    (username, first_name, last_name, now, user_id),
                )
            cur.execute(self._sql("SELECT * FROM users WHERE user_id = ?"), (user_id,))
            return self._fetchone(cur)  # type: ignore[return-value]

    def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(self._sql("SELECT * FROM users WHERE user_id = ?"), (user_id,))
            return self._fetchone(cur)

    def get_user_by_username_or_id(self, identifier: str) -> Optional[Dict[str, Any]]:
        cleaned = identifier.strip()
        if cleaned.startswith("https://t.me/"):
            cleaned = cleaned.removeprefix("https://t.me/").strip("/")
        elif cleaned.startswith("t.me/"):
            cleaned = cleaned.removeprefix("t.me/").strip("/")
        cleaned = cleaned.lstrip("@").strip()
        if not cleaned:
            return None

        with self.connection() as conn:
            cur = conn.cursor()
            if cleaned.isdigit():
                cur.execute(
                    self._sql("SELECT * FROM users WHERE user_id = ?"), (int(cleaned),)
                )
                row = self._fetchone(cur)
                if row is not None:
                    return row
            cur.execute(
                self._sql(
                    """
                    SELECT * FROM users
                    WHERE LOWER(username) = LOWER(?)
                    ORDER BY updated_at DESC
                    LIMIT 1
                    """
                ),
                (cleaned,),
            )
            return self._fetchone(cur)

    def set_user_lang(self, user_id: int, lang: str) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql("UPDATE users SET lang = ?, updated_at = ? WHERE user_id = ?"),
                (lang, now, user_id),
            )

    def set_subscription_verified(self, user_id: int, verified: bool) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    "UPDATE users SET subscribed_verified = ?, updated_at = ? WHERE user_id = ?"
                ),
                (1 if verified else 0, now, user_id),
            )

    def set_repost_verified(self, user_id: int, verified: bool) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    "UPDATE users SET repost_verified = ?, updated_at = ? WHERE user_id = ?"
                ),
                (1 if verified else 0, now, user_id),
            )

    def increment_failed_attempts(self, user_id: int) -> int:
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    """
                    UPDATE users
                    SET failed_attempts = failed_attempts + 1, updated_at = ?
                    WHERE user_id = ?
                    """
                ),
                (now, user_id),
            )
            cur.execute(
                self._sql("SELECT failed_attempts FROM users WHERE user_id = ?"), (user_id,)
            )
            row = self._fetchone(cur)
            return int(row["failed_attempts"]) if row else 1

    def set_manual_review_requested(self, user_id: int, requested: bool = True) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    "UPDATE users SET manual_review_requested = ?, updated_at = ? WHERE user_id = ?"
                ),
                (1 if requested else 0, now, user_id),
            )

    def save_invite_link_if_absent(self, user_id: int, invite_link: str) -> str:
        """Atomically stores the invite link only if the user doesn't already have one."""
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql("SELECT invite_link FROM users WHERE user_id = ?"), (user_id,)
            )
            row = self._fetchone(cur)
            if row and row.get("invite_link"):
                return str(row["invite_link"])
            cur.execute(
                self._sql(
                    """
                    UPDATE users
                    SET invite_link = ?, invite_created_at = ?, updated_at = ?
                    WHERE user_id = ? AND (invite_link IS NULL OR invite_link = '')
                    """
                ),
                (invite_link, now, now, user_id),
            )
            cur.execute(
                self._sql("SELECT invite_link FROM users WHERE user_id = ?"), (user_id,)
            )
            updated = self._fetchone(cur)
            return str(updated["invite_link"]) if updated and updated.get("invite_link") else invite_link

    def mark_joined_group(self, user_id: int) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    "UPDATE users SET joined_group = 1, updated_at = ? WHERE user_id = ?"
                ),
                (now, user_id),
            )

    def has_active_screenshot(self, user_id: int) -> bool:
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    """
                    SELECT id FROM screenshots
                    WHERE user_id = ? AND status IN ('pending', 'processing')
                    LIMIT 1
                    """
                ),
                (user_id,),
            )
            return self._fetchone(cur) is not None

    def is_duplicate_screenshot_from_other_user(
        self, user_id: int, sha256_hash: str, file_unique_id: Optional[str]
    ) -> bool:
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    """
                    SELECT id FROM screenshots
                    WHERE user_id != ?
                      AND status IN ('pending', 'processing', 'approved')
                      AND (sha256_hash = ? OR (file_unique_id IS NOT NULL AND file_unique_id = ?))
                    LIMIT 1
                    """
                ),
                (user_id, sha256_hash, file_unique_id or ""),
            )
            return self._fetchone(cur) is not None

    def enqueue_screenshot(
        self,
        user_id: int,
        telegram_file_id: str,
        file_unique_id: Optional[str],
        sha256_hash: str,
        mime_type: str,
        image_b64: str,
    ) -> int:
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            if self.is_postgres:
                cur.execute(
                    """
                    INSERT INTO screenshots (
                        user_id, telegram_file_id, file_unique_id, sha256_hash,
                        mime_type, image_b64, status, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, 'pending', %s)
                    RETURNING id
                    """,
                    (
                        user_id,
                        telegram_file_id,
                        file_unique_id,
                        sha256_hash,
                        mime_type,
                        image_b64,
                        now,
                    ),
                )
                row = self._fetchone(cur)
                return int(row["id"])  # type: ignore[index]
            else:
                cur.execute(
                    """
                    INSERT INTO screenshots (
                        user_id, telegram_file_id, file_unique_id, sha256_hash,
                        mime_type, image_b64, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                    """,
                    (
                        user_id,
                        telegram_file_id,
                        file_unique_id,
                        sha256_hash,
                        mime_type,
                        image_b64,
                        now,
                    ),
                )
                return int(cur.lastrowid)  # type: ignore[arg-type]

    def get_latest_screenshot_for_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    """
                    SELECT id, user_id, telegram_file_id, status, rejection_reason, created_at
                    FROM screenshots
                    WHERE user_id = ?
                    ORDER BY id DESC
                    LIMIT 1
                    """
                ),
                (user_id,),
            )
            return self._fetchone(cur)

    def reset_all_processing_to_pending(self) -> int:
        """Force-resets all 'processing' screenshots back to 'pending' (used on redeploy & /recheck)."""
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE screenshots SET status = 'pending', checked_at = NULL WHERE status = 'processing'"
            )
            return int(cur.rowcount or 0)

    def claim_pending_screenshots(self, limit: int = 1) -> List[Dict[str, Any]]:
        """
        Recovers stale 'processing' rows (>45s old) and atomically claims up to `limit`
        pending screenshots (1 at a time by default so rows move in real time).
        """
        now = utc_now_iso()
        stale_cutoff = (datetime.now(timezone.utc) - timedelta(seconds=90)).isoformat()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    """
                    UPDATE screenshots
                    SET status = 'pending', checked_at = NULL
                    WHERE status = 'processing'
                      AND (checked_at IS NULL OR checked_at < ?)
                    """
                ),
                (stale_cutoff,),
            )
            if self.is_postgres:
                cur.execute(
                    """
                    SELECT id, user_id, telegram_file_id, mime_type, image_b64, retry_count
                    FROM screenshots
                    WHERE status = 'pending'
                    ORDER BY id ASC
                    LIMIT %s
                    FOR UPDATE SKIP LOCKED
                    """,
                    (limit,),
                )
            else:
                cur.execute(
                    """
                    SELECT id, user_id, telegram_file_id, mime_type, image_b64, retry_count
                    FROM screenshots
                    WHERE status = 'pending'
                    ORDER BY id ASC
                    LIMIT ?
                    """,
                    (limit,),
                )
            rows = self._fetchall(cur)
            if not rows:
                return []
            ids = [r["id"] for r in rows]
            placeholders = ",".join([self._ph] * len(ids))
            cur.execute(
                f"UPDATE screenshots SET status = 'processing', checked_at = {self._ph} WHERE id IN ({placeholders})",
                (now, *ids),
            )
            return rows

    def complete_screenshot_check(
        self,
        screenshot_id: int,
        approved: bool,
        ai_verdict_json: str,
        rejection_reason: str = "",
        keep_image: bool = False,
    ) -> None:
        now = utc_now_iso()
        new_status = "approved" if approved else "rejected"
        with self.connection() as conn:
            cur = conn.cursor()
            if keep_image:
                cur.execute(
                    self._sql(
                        """
                        UPDATE screenshots
                        SET status = ?, ai_verdict_json = ?, rejection_reason = ?, checked_at = ?
                        WHERE id = ?
                        """
                    ),
                    (new_status, ai_verdict_json, rejection_reason, now, screenshot_id),
                )
            else:
                cur.execute(
                    self._sql(
                        """
                        UPDATE screenshots
                        SET status = ?, ai_verdict_json = ?, rejection_reason = ?,
                            image_b64 = NULL, checked_at = ?
                        WHERE id = ?
                        """
                    ),
                    (new_status, ai_verdict_json, rejection_reason, now, screenshot_id),
                )

    def set_latest_screenshot_admin_decision(self, user_id: int, approved: bool) -> None:
        """Updates the user's latest screenshot row in `screenshots` when an admin clicks Approve/Reject."""
        now = utc_now_iso()
        new_status = "approved" if approved else "rejected"
        note = "Approved by admin" if approved else "Rejected by admin"
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    "SELECT id FROM screenshots WHERE user_id = ? ORDER BY id DESC LIMIT 1"
                ),
                (user_id,),
            )
            latest = self._fetchone(cur)
            if latest:
                cur.execute(
                    self._sql(
                        """
                        UPDATE screenshots
                        SET status = ?, rejection_reason = ?, image_b64 = NULL, checked_at = ?
                        WHERE id = ?
                        """
                    ),
                    (new_status, note, now, int(latest["id"])),
                )

    def requeue_or_fail_screenshot(
        self, screenshot_id: int, error_msg: str, max_retries: int = 3
    ) -> bool:
        """Returns True if requeued for retry, False if permanently marked as error."""
        now = utc_now_iso()
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql("SELECT retry_count FROM screenshots WHERE id = ?"),
                (screenshot_id,),
            )
            row = self._fetchone(cur)
            retries = (int(row["retry_count"]) if row else 0) + 1
            if retries <= max_retries:
                cur.execute(
                    self._sql(
                        """
                        UPDATE screenshots
                        SET status = 'pending', retry_count = ?, rejection_reason = ?
                        WHERE id = ?
                        """
                    ),
                    (retries, error_msg[:500], screenshot_id),
                )
                return True
            else:
                cur.execute(
                    self._sql(
                        """
                        UPDATE screenshots
                        SET status = 'error', retry_count = ?, rejection_reason = ?,
                            image_b64 = NULL, checked_at = ?
                        WHERE id = ?
                        """
                    ),
                    (retries, error_msg[:500], now, screenshot_id),
                )
                return False

    def get_stats(self) -> Dict[str, int]:
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) AS cnt FROM users")
            total_users = int(self._fetchone(cur)["cnt"])  # type: ignore[index]

            cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE subscribed_verified = 1")
            sub_verified = int(self._fetchone(cur)["cnt"])  # type: ignore[index]

            cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE repost_verified = 1")
            repost_verified = int(self._fetchone(cur)["cnt"])  # type: ignore[index]

            cur.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE invite_link IS NOT NULL AND invite_link != ''"
            )
            links_issued = int(self._fetchone(cur)["cnt"])  # type: ignore[index]

            cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE joined_group = 1")
            joined_group = int(self._fetchone(cur)["cnt"])  # type: ignore[index]

            cur.execute(
                "SELECT COUNT(*) AS cnt FROM screenshots WHERE status IN ('pending', 'processing')"
            )
            pending_queue = int(self._fetchone(cur)["cnt"])  # type: ignore[index]

            return {
                "total_users": total_users,
                "subscribed_verified": sub_verified,
                "repost_verified": repost_verified,
                "links_issued": links_issued,
                "joined_group": joined_group,
                "pending_queue": pending_queue,
            }

    def get_all_user_ids(self) -> List[int]:
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT user_id FROM users")
            return [int(r["user_id"]) for r in self._fetchall(cur)]

    def get_users_with_screenshot_error(
        self, since_iso: str = "2026-12-20"
    ) -> List[Dict[str, Any]]:
        """
        Returns users who experienced an image/AI verification error on or after `since_iso`
        and have not yet been verified or received an invite link.
        """
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(
                self._sql(
                    """
                    SELECT * FROM users
                    WHERE (invite_link IS NULL OR invite_link = '')
                      AND repost_verified = 0
                      AND EXISTS (
                          SELECT 1 FROM screenshots s
                          WHERE s.user_id = users.user_id
                            AND s.created_at >= ?
                            AND (
                                s.status = 'error'
                                OR s.ai_verdict_json = ?
                                OR s.retry_count > 0
                                OR s.rejection_reason LIKE ?
                                OR s.rejection_reason LIKE ?
                                OR s.rejection_reason LIKE ?
                            )
                      )
                    ORDER BY updated_at DESC
                    """
                ),
                (
                    since_iso,
                    '{"error": true}',
                    "%Error code:%",
                    "%AI technical error:%",
                    "%service_unavailable%",
                ),
            )
            return self._fetchall(cur)
