"""SQLite-backed local account storage."""

import base64
import hashlib
import hmac
import os
import re
import sqlite3
from pathlib import Path


USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
COMMON_PASSWORDS = {
    "1234567890",
    "password12",
    "password123",
    "qwerty1234",
    "administrator",
    "jupyterhub",
}


class PasswordStore:
    def __init__(self, database_path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self):
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL,
                    is_admin INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL
                        CHECK(status IN ('pending', 'approved', 'rejected')),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(users)").fetchall()
            }
            if "is_admin" not in columns:
                connection.execute(
                    "ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0"
                )
        os.chmod(self.database_path, 0o600)

    @staticmethod
    def validate_username(username):
        if not USERNAME_PATTERN.fullmatch(username):
            raise ValueError(
                "用户名需为 3-32 位小写字母、数字、点、下划线或连字符"
            )

    @staticmethod
    def normalize_username(username):
        return (username or "").strip().lower()

    @staticmethod
    def validate_password(password):
        if len(password) < 10:
            raise ValueError("密码至少需要 10 位")
        if password.lower() in COMMON_PASSWORDS:
            raise ValueError("不能使用常见弱密码")

    @staticmethod
    def _hash_password(password):
        salt = os.urandom(16)
        iterations = 390000
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iterations
        )
        return "$".join(
            (
                "pbkdf2_sha256",
                str(iterations),
                base64.b64encode(salt).decode("ascii"),
                base64.b64encode(digest).decode("ascii"),
            )
        )

    @staticmethod
    def _verify_password(password, encoded):
        try:
            algorithm, iterations, salt_text, digest_text = encoded.split("$", 3)
            if algorithm != "pbkdf2_sha256":
                return False
            salt = base64.b64decode(salt_text)
            expected = base64.b64decode(digest_text)
            actual = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), salt, int(iterations)
            )
            return hmac.compare_digest(actual, expected)
        except (ValueError, TypeError):
            return False

    def user_exists(self, username):
        username = self.normalize_username(username)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)
            ).fetchone()
        return row is not None

    def register(self, username, password):
        self.validate_username(username)
        self.validate_password(password)
        if self.user_exists(username):
            raise ValueError("用户名已存在，请联系管理员")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO users (username, password_hash, status)
                VALUES (?, ?, 'pending')
                """,
                (username, self._hash_password(password)),
            )

    def ensure_admin(self, username, password):
        self.validate_username(username)
        self.validate_password(password)
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)
            ).fetchone()
            if existing is None:
                connection.execute(
                    """
                    INSERT INTO users
                        (username, password_hash, is_admin, status)
                    VALUES (?, ?, 1, 'approved')
                    """,
                    (username, self._hash_password(password)),
                )
            else:
                connection.execute(
                    """
                    UPDATE users
                    SET is_admin = 1, status = 'approved',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE username = ?
                    """,
                    (username,),
                )

    def authenticate(self, username, password):
        username = self.normalize_username(username)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT password_hash, status FROM users WHERE username = ?",
                (username,),
            ).fetchone()
        if row is None or row["status"] != "approved":
            return False
        return self._verify_password(password, row["password_hash"])

    def is_admin(self, username):
        username = self.normalize_username(username)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT is_admin FROM users WHERE username = ?", (username,)
            ).fetchone()
        return row is not None and bool(row["is_admin"])

    def has_admin(self):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM users WHERE is_admin = 1 LIMIT 1"
            ).fetchone()
        return row is not None

    def claim_admin(self, username, password):
        self.validate_username(username)
        self.validate_password(password)
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            existing_admin = connection.execute(
                "SELECT 1 FROM users WHERE is_admin = 1 LIMIT 1"
            ).fetchone()
            if existing_admin is not None:
                connection.rollback()
                return False
            existing_user = connection.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)
            ).fetchone()
            if existing_user is not None:
                connection.rollback()
                raise ValueError("用户名已存在，请更换用户名")
            connection.execute(
                """
                INSERT INTO users
                    (username, password_hash, is_admin, status)
                VALUES (?, ?, 1, 'approved')
                """,
                (username, self._hash_password(password)),
            )
            connection.commit()
            return True
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def is_authorized(self, username):
        username = self.normalize_username(username)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT status FROM users WHERE username = ?", (username,)
            ).fetchone()
        return row is not None and row["status"] == "approved"

    def list_users(self):
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT username, is_admin, status, created_at, updated_at
                FROM users
                ORDER BY
                    CASE status
                        WHEN 'pending' THEN 0
                        WHEN 'rejected' THEN 1
                        ELSE 2
                    END,
                    username
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def set_status(self, username, status):
        username = self.normalize_username(username)
        if status not in {"pending", "approved", "rejected"}:
            raise ValueError("Invalid account status")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT is_admin FROM users WHERE username = ?", (username,)
            ).fetchone()
            if row is not None and row["is_admin"] and status != "approved":
                raise ValueError("Administrator account cannot be rejected")
            cursor = connection.execute(
                """
                UPDATE users
                SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE username = ?
                """,
                (status, username),
            )
            if cursor.rowcount != 1:
                raise ValueError("User not found")

