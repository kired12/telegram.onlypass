"""Слой хранения OnlyPass.

Модуль предоставляет небольшой API совместимости, используемый по проекту:
- op_db_register
- op_db_change
- op_db_delete
- op_db_get_value
- op_db_load

Исторически проект хранил все в JSON и переписывал его при каждом запросе.
Такой подход легко ломается при конкурентных записях и плохо развивается.

Теперь используется SQLite (встроен в Python) при сохранении публичного API.

Схема создается автоматически. При первом запуске, если найден старый
database.json и SQLite-база пуста, выполняется миграция по принципу best-effort.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any, Optional


prefix = "op_"


def _project_root() -> Path:
    # .../OnlyPass/database/database.py -> .../OnlyPass
    return Path(__file__).resolve().parent.parent


def _default_db_path() -> Path:
    root = _project_root()
    return root / "database" / "onlypass.db"


def _get_db_path() -> Path:
    # Разрешаем переопределение для деплоя.
    env = os.environ.get("ONLYPASS_DB_PATH", "").strip()
    if env:
        return Path(env)
    return _default_db_path()


class op_Database:
    """Тонкая обертка над SQLite с потокобезопасным доступом."""

    def __init__(self, path: Optional[Path] = None):
        self.path = path or _get_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)

        # Одного локера достаточно, потому что операции короткие.
        self._lock = threading.Lock()

        self._init_db()
        self._maybe_migrate_legacy_json()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path.as_posix(), timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL,
                    vip TEXT NOT NULL,
                    passwords_count INTEGER NOT NULL,
                    first_login TEXT NOT NULL
                );
                """
            )
            conn.commit()

    def _legacy_json_path(self) -> Path:
        # Изначально database.json лежал в корне проекта.
        # В некоторых копиях он находится в /database.
        root = _project_root()
        candidates = [root / "database.json", root / "database" / "database.json"]
        for c in candidates:
            if c.exists() and c.is_file():
                return c
        # По умолчанию используем root/database.json для сообщений об ошибках.
        return root / "database.json"

    def _is_empty(self) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()
            return int(row["n"]) == 0

    def _maybe_migrate_legacy_json(self) -> None:
        legacy_path = self._legacy_json_path()
        if not legacy_path.exists() or not legacy_path.is_file():
            return
        if not self._is_empty():
            return

        try:
            raw = legacy_path.read_text(encoding="utf-8")
            legacy = json.loads(raw)
        except Exception:
            # Best-effort: если JSON битый, продолжаем с пустой БД.
            return

        # Ожидаемый формат: {"op_<user_id>": { ... fields ... }}
        with self._lock, self._connect() as conn:
            for key, value in legacy.items():
                if not isinstance(key, str) or not key.startswith(prefix):
                    continue
                try:
                    user_id = int(key[len(prefix) :])
                except ValueError:
                    continue
                if not isinstance(value, dict):
                    continue

                username = str(value.get("username", "None"))
                vip = str(value.get("VIP", "false"))
                first_login = str(value.get("first_login", "never"))

                # Нормализуем числовой счетчик.
                pc = value.get("passwords_count", 0)
                try:
                    passwords_count = int(pc)
                except Exception:
                    passwords_count = 0

                conn.execute(
                    """
                    INSERT OR REPLACE INTO users(user_id, username, vip, passwords_count, first_login)
                    VALUES(?, ?, ?, ?, ?)
                    """,
                    (user_id, username, vip, passwords_count, first_login),
                )
            conn.commit()

    def display(self) -> dict[str, dict[str, Any]]:
        """Возвращает всю БД (для отладки)."""
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY user_id").fetchall()
            return {
                f"{prefix}{int(r['user_id'])}": {
                    "username": r["username"],
                    "VIP": r["vip"],
                    "passwords_count": int(r["passwords_count"]),
                    "first_login": r["first_login"],
                }
                for r in rows
            }

    def upsert_user(self, user_id: int, username: str) -> None:
        username = _normalize_username(username)
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT user_id, vip, passwords_count, first_login FROM users WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO users(user_id, username, vip, passwords_count, first_login)
                    VALUES(?, ?, 'false', 0, 'never')
                    """,
                    (user_id, username),
                )
            else:
                conn.execute(
                    "UPDATE users SET username=? WHERE user_id=?",
                    (username, user_id),
                )
            conn.commit()

    def set_field(self, user_id: int, field: str, value: Any) -> None:
        if field not in {"username", "VIP", "passwords_count", "first_login"}:
            raise ValueError(f"Unsupported field: {field}")

        # Внутреннее сопоставление имен столбцов
        col_map = {
            "username": "username",
            "VIP": "vip",
            "passwords_count": "passwords_count",
            "first_login": "first_login",
        }
        col = col_map[field]

        with self._lock, self._connect() as conn:
            # Гарантируем, что пользователь существует.
            conn.execute(
                """
                INSERT OR IGNORE INTO users(user_id, username, vip, passwords_count, first_login)
                VALUES(?, 'None', 'false', 0, 'never')
                """,
                (user_id,),
            )

            if col == "passwords_count":
                try:
                    value = int(value)
                except Exception:
                    value = 0

            conn.execute(f"UPDATE users SET {col}=? WHERE user_id=?", (value, user_id))
            conn.commit()

    def delete_user(self, user_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM users WHERE user_id=?", (user_id,))
            conn.commit()

    def get_field(self, user_id: int, field: str) -> Any:
        col_map = {
            "username": "username",
            "VIP": "vip",
            "passwords_count": "passwords_count",
            "first_login": "first_login",
        }
        if field not in col_map:
            raise ValueError(f"Unsupported field: {field}")

        col = col_map[field]
        with self._lock, self._connect() as conn:
            row = conn.execute(f"SELECT {col} FROM users WHERE user_id=?", (user_id,)).fetchone()
            if row is None:
                return None
            val = row[col]
            if field == "passwords_count":
                return int(val)
            return val


def _normalize_username(username: Optional[str]) -> str:
    if not username:
        return "None"
    username = username.strip()
    if not re.match(r"^[a-zA-Z0-9_]+$", username):
        return "None"
    return username


# API совместимости
_db = op_Database()


def op_db_load() -> dict[str, dict[str, Any]]:
    return _db.display()


def op_db_register(user_id: int, username: Optional[str]) -> None:
    _db.upsert_user(int(user_id), _normalize_username(username))


def op_db_change(user_id: int, subject: str, value: Any) -> None:
    _db.set_field(int(user_id), subject, value)


def op_db_delete(user_id: int) -> None:
    _db.delete_user(int(user_id))


def op_db_get_value(user_id: int, field: str) -> Any:
    return _db.get_field(int(user_id), field)


def db_username(user_id: int) -> Any:
    return op_db_get_value(user_id, "username")


def db_VIP(user_id: int) -> Any:
    return op_db_get_value(user_id, "VIP")


def db_passwords_count(user_id: int) -> Any:
    return op_db_get_value(user_id, "passwords_count")


def db_first_login(user_id: int) -> Any:
    return op_db_get_value(user_id, "first_login")
