"""Слой хранения OnlyPass.

Сохраняет публичный API совместимости (op_db_register, op_db_change, ...)
и добавляет индексированную телеметрию (кто, где, что, когда) для Rich-админки.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

prefix = "op_"
MSK_TZ = ZoneInfo("Europe/Moscow")


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _default_db_path() -> Path:
    return _project_root() / "database" / "onlypass.db"


def _get_db_path() -> Path:
    env = os.environ.get("ONLYPASS_DB_PATH", "").strip()
    dotenv = _project_root() / ".env"
    if dotenv.exists():
        for raw_line in dotenv.read_text(encoding="utf-8").splitlines():
            key, separator, value = raw_line.strip().partition("=")
            if separator and key.strip() == "ONLYPASS_DB_PATH":
                env = value.strip().strip('"').strip("'")
                break
    if env:
        path = Path(env).expanduser()
        return path if path.is_absolute() else _project_root() / path
    return _default_db_path()


def _parse_first_login_ts(value: str | None) -> int:
    if not value or value in {"never", "None", "*"}:
        return 0
    for fmt in ("%H:%M %d.%m.%Y", "%d.%m.%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(value.strip(), fmt).replace(tzinfo=MSK_TZ)
            return int(dt.timestamp())
        except ValueError:
            continue
    return 0


class op_Database:
    """Потокобезопасная обёртка над SQLite для OnlyPass и телеметрии."""

    def __init__(self, path: Optional[Path] = None):
        self.path = path or _get_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()
        self._maybe_migrate_legacy_json()
        self._backfill_user_timestamps()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path.as_posix(), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=10000")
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
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            extra_cols = {
                "fullname": "TEXT NOT NULL DEFAULT ''",
                "first_seen_ts": "INTEGER NOT NULL DEFAULT 0",
                "last_seen_ts": "INTEGER NOT NULL DEFAULT 0",
                "last_screen": "TEXT NOT NULL DEFAULT ''",
                "last_action": "TEXT NOT NULL DEFAULT ''",
                "total_actions": "INTEGER NOT NULL DEFAULT 0",
            }
            for col, ddl in extra_cols.items():
                if col not in existing_cols:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    username TEXT NOT NULL DEFAULT 'None',
                    fullname TEXT NOT NULL DEFAULT '',
                    chat_type TEXT NOT NULL DEFAULT 'private',
                    screen TEXT NOT NULL DEFAULT '',
                    action TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ok',
                    summary TEXT NOT NULL DEFAULT '',
                    meta_json TEXT NOT NULL DEFAULT '{}'
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_op_events_ts ON admin_events(created_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_op_events_user_ts ON admin_events(user_id, created_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_op_events_status_ts ON admin_events(status, created_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_op_events_action_ts ON admin_events(action, created_at DESC)")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            for key, default in (("notify_new_user", "0"), ("notify_payment", "1"), ("notify_error", "1")):
                conn.execute("INSERT OR IGNORE INTO admin_settings(key, value) VALUES(?, ?)", (key, default))
            conn.commit()

    def _legacy_json_path(self) -> Path:
        root = _project_root()
        for c in (root / "database.json", root / "database" / "database.json"):
            if c.exists() and c.is_file():
                return c
        return root / "database.json"

    def _is_empty(self) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()
            return int(row["n"]) == 0

    def _maybe_migrate_legacy_json(self) -> None:
        legacy_path = self._legacy_json_path()
        if not legacy_path.exists() or not legacy_path.is_file() or not self._is_empty():
            return
        try:
            legacy = json.loads(legacy_path.read_text(encoding="utf-8"))
        except Exception:
            return
        with self._lock, self._connect() as conn:
            for key, value in legacy.items():
                if not isinstance(key, str) or not key.startswith(prefix) or not isinstance(value, dict):
                    continue
                try:
                    user_id = int(key[len(prefix) :])
                    passwords_count = int(value.get("passwords_count", 0))
                except Exception:
                    continue
                username = str(value.get("username", "None"))
                vip = str(value.get("VIP", "false"))
                first_login = str(value.get("first_login", "never"))
                ts = _parse_first_login_ts(first_login)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO users(user_id, username, vip, passwords_count, first_login, first_seen_ts, last_seen_ts)
                    VALUES(?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, username, vip, passwords_count, first_login, ts, ts),
                )
            conn.commit()

    def _backfill_user_timestamps(self) -> None:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT user_id, first_login, first_seen_ts, last_seen_ts FROM users WHERE first_seen_ts = 0 AND first_login != 'never'"
            ).fetchall()
            for r in rows:
                ts = _parse_first_login_ts(r["first_login"])
                if ts > 0:
                    last_ts = int(r["last_seen_ts"] or 0) or ts
                    conn.execute(
                        "UPDATE users SET first_seen_ts=?, last_seen_ts=? WHERE user_id=?",
                        (ts, last_ts, r["user_id"]),
                    )
            conn.commit()

    def display(self) -> dict[str, dict[str, Any]]:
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
        now_ts = int(time.time())
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT user_id, first_seen_ts FROM users WHERE user_id=?", (user_id,)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO users(user_id, username, vip, passwords_count, first_login, first_seen_ts, last_seen_ts)
                    VALUES(?, ?, 'false', 0, 'never', ?, ?)
                    """,
                    (user_id, username, now_ts, now_ts),
                )
            else:
                first_ts = int(existing["first_seen_ts"] or 0) or now_ts
                conn.execute(
                    "UPDATE users SET username=?, first_seen_ts=?, last_seen_ts=? WHERE user_id=?",
                    (username, first_ts, now_ts, user_id),
                )
            conn.commit()

    def set_field(self, user_id: int, field: str, value: Any) -> None:
        col_map = {"username": "username", "VIP": "vip", "passwords_count": "passwords_count", "first_login": "first_login"}
        if field not in col_map:
            raise ValueError(f"Unsupported field: {field}")
        col = col_map[field]
        now_ts = int(time.time())
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO users(user_id, username, vip, passwords_count, first_login, first_seen_ts, last_seen_ts)
                VALUES(?, 'None', 'false', 0, 'never', ?, ?)
                """,
                (user_id, now_ts, now_ts),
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
        col_map = {"username": "username", "VIP": "vip", "passwords_count": "passwords_count", "first_login": "first_login"}
        if field not in col_map:
            raise ValueError(f"Unsupported field: {field}")
        col = col_map[field]
        with self._lock, self._connect() as conn:
            row = conn.execute(f"SELECT {col} FROM users WHERE user_id=?", (user_id,)).fetchone()
            if row is None:
                return None
            val = row[col]
            return int(val) if field == "passwords_count" else val

    # --- Телеметрия и админские запросы ---

    def touch_user(
        self,
        user_id: int,
        username: Optional[str],
        fullname: Optional[str],
        *,
        screen: str | None = None,
    ) -> bool:
        """Регистрирует/обновляет метаданные пользователя. Возвращает True, если пользователь новый."""
        norm_user = _normalize_username(username)
        clean_name = (fullname or "").strip()[:120]
        now_ts = int(time.time())
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT user_id, first_seen_ts, username, fullname FROM users WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO users(
                        user_id, username, vip, passwords_count, first_login,
                        fullname, first_seen_ts, last_seen_ts, last_screen, last_action, total_actions
                    )
                    VALUES(?, ?, 'false', 0, 'never', ?, ?, ?, ?, 'start', 0)
                    """,
                    (user_id, norm_user, clean_name, now_ts, now_ts, screen or ""),
                )
                conn.commit()
                return True
            first_ts = int(existing["first_seen_ts"] or 0) or now_ts
            new_uname = norm_user if norm_user != "None" else existing["username"]
            new_fname = clean_name or existing["fullname"]
            if screen:
                conn.execute(
                    """
                    UPDATE users
                    SET username=?, fullname=?, first_seen_ts=?, last_seen_ts=?, last_screen=?
                    WHERE user_id=?
                    """,
                    (new_uname, new_fname, first_ts, now_ts, screen, user_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE users
                    SET username=?, fullname=?, first_seen_ts=?, last_seen_ts=?
                    WHERE user_id=?
                    """,
                    (new_uname, new_fname, first_ts, now_ts, user_id),
                )
            conn.commit()
            return False

    def log_event(
        self,
        *,
        user_id: int,
        username: Optional[str],
        fullname: Optional[str],
        chat_type: str,
        screen: str,
        action: str,
        status: str = "ok",
        summary: str = "",
        meta: dict[str, Any] | None = None,
    ) -> None:
        now_ts = int(time.time())
        norm_user = _normalize_username(username)
        clean_name = (fullname or "").strip()[:120]
        meta_str = json.dumps(meta or {}, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO admin_events(
                    created_at, user_id, username, fullname, chat_type, screen, action, status, summary, meta_json
                )
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (now_ts, int(user_id), norm_user, clean_name, chat_type, screen, action, status, summary[:240], meta_str),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO users(user_id, username, vip, passwords_count, first_login, fullname, first_seen_ts, last_seen_ts)
                VALUES(?, ?, 'false', 0, 'never', ?, ?, ?)
                """,
                (int(user_id), norm_user, clean_name, now_ts, now_ts),
            )
            conn.execute(
                """
                UPDATE users
                SET last_seen_ts=?,
                    last_screen=CASE WHEN ? != '' THEN ? ELSE last_screen END,
                    last_action=?,
                    total_actions=total_actions + 1
                WHERE user_id=?
                """,
                (now_ts, screen, screen, summary[:120] or action, int(user_id)),
            )
            conn.commit()

    def get_dashboard_stats(self) -> dict[str, Any]:
        now_ts = int(time.time())
        t_24h = now_ts - 86400
        t_7d = now_ts - 7 * 86400
        biz_actions = ("generate_password", "stars_payment", "create_config", "start")
        placeholders = ",".join("?" for _ in biz_actions)

        with self._lock, self._connect() as conn:
            total_users = int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
            vip_users = int(conn.execute("SELECT COUNT(*) FROM users WHERE vip = 'true'").fetchone()[0])
            total_passwords = int(conn.execute("SELECT COALESCE(SUM(passwords_count), 0) FROM users").fetchone()[0])

            def _window(since: int) -> dict[str, int]:
                if since > 0:
                    active_u = int(conn.execute("SELECT COUNT(DISTINCT user_id) FROM admin_events WHERE created_at >= ?", (since,)).fetchone()[0])
                    new_u = int(conn.execute("SELECT COUNT(*) FROM users WHERE first_seen_ts >= ?", (since,)).fetchone()[0])
                    gens = int(conn.execute("SELECT COUNT(*) FROM admin_events WHERE action = 'generate_password' AND created_at >= ?", (since,)).fetchone()[0])
                    pays = int(conn.execute("SELECT COUNT(*) FROM admin_events WHERE action = 'stars_payment' AND created_at >= ?", (since,)).fetchone()[0])
                    errs = int(conn.execute("SELECT COUNT(*) FROM admin_events WHERE status = 'error' AND created_at >= ?", (since,)).fetchone()[0])
                    biz = int(conn.execute(f"SELECT COUNT(*) FROM admin_events WHERE action IN ({placeholders}) AND created_at >= ?", (*biz_actions, since)).fetchone()[0])
                else:
                    active_u = total_users
                    new_u = total_users
                    gens = int(conn.execute("SELECT COUNT(*) FROM admin_events WHERE action = 'generate_password'").fetchone()[0])
                    pays = int(conn.execute("SELECT COUNT(*) FROM admin_events WHERE action = 'stars_payment'").fetchone()[0])
                    errs = int(conn.execute("SELECT COUNT(*) FROM admin_events WHERE status = 'error'").fetchone()[0])
                    biz = int(conn.execute(f"SELECT COUNT(*) FROM admin_events WHERE action IN ({placeholders})", biz_actions).fetchone()[0])
                return {
                    "active_users": active_u,
                    "new_users": new_u,
                    "generations": gens,
                    "payments": pays,
                    "errors": errs,
                    "biz": biz,
                }

            recent = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM admin_events ORDER BY created_at DESC, id DESC LIMIT 5"
                ).fetchall()
            ]
            total_events = int(conn.execute("SELECT COUNT(*) FROM admin_events").fetchone()[0])
            return {
                "total_users": total_users,
                "vip_users": vip_users,
                "total_passwords": total_passwords,
                "total_events": total_events,
                "w24": _window(t_24h),
                "w7d": _window(t_7d),
                "wall": _window(0),
                "recent": recent,
            }

    def get_events(
        self,
        *,
        filter_kind: str = "all",
        limit: int = 8,
        offset: int = 0,
        user_id: int | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        where = []
        params: list[Any] = []
        if user_id is not None:
            where.append("user_id = ?")
            params.append(int(user_id))
        if filter_kind == "biz":
            where.append("action IN ('generate_password', 'stars_payment', 'vip_invoice', 'create_config', 'start')")
        elif filter_kind == "screen":
            where.append("action = 'screen_view'")
        elif filter_kind == "err":
            where.append("status = 'error'")
        elif filter_kind == "pay":
            where.append("action IN ('stars_payment', 'vip_invoice')")

        clause = ("WHERE " + " AND ".join(where)) if where else ""
        with self._lock, self._connect() as conn:
            total = int(conn.execute(f"SELECT COUNT(*) FROM admin_events {clause}", params).fetchone()[0])
            rows = [
                dict(r)
                for r in conn.execute(
                    f"SELECT * FROM admin_events {clause} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                    (*params, limit, offset),
                ).fetchall()
            ]
            return rows, total

    def get_users(self, *, sort_by: str = "act", limit: int = 6, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        order = {
            "act": "last_seen_ts DESC, user_id DESC",
            "new": "first_seen_ts DESC, user_id DESC",
            "top": "passwords_count DESC, total_actions DESC, last_seen_ts DESC",
        }.get(sort_by, "last_seen_ts DESC, user_id DESC")
        with self._lock, self._connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
            rows = [
                dict(r)
                for r in conn.execute(
                    f"SELECT * FROM users ORDER BY {order} LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
            ]
            return rows, total

    def find_users(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        q = query.strip().lstrip("@")
        if not q:
            return []
        with self._lock, self._connect() as conn:
            if q.isdigit():
                rows = conn.execute(
                    "SELECT * FROM users WHERE user_id = ? OR CAST(user_id AS TEXT) LIKE ? LIMIT ?",
                    (int(q), f"%{q}%", limit),
                ).fetchall()
            else:
                pattern = f"%{q}%"
                rows = conn.execute(
                    "SELECT * FROM users WHERE LOWER(username) LIKE LOWER(?) OR LOWER(fullname) LIKE LOWER(?) ORDER BY last_seen_ts DESC LIMIT ?",
                    (pattern, pattern, limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_user_card(self, user_id: int, *, events_limit: int = 10, events_offset: int = 0) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            u = conn.execute("SELECT * FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
            if u is None:
                return None
            total_events = int(conn.execute("SELECT COUNT(*) FROM admin_events WHERE user_id = ?", (int(user_id),)).fetchone()[0])
            events = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM admin_events WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                    (int(user_id), events_limit, events_offset),
                ).fetchall()
            ]
            return {"user": dict(u), "events": events, "total_events": total_events}

    def toggle_vip(self, user_id: int) -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT vip FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
            current = row["vip"] if row else "false"
            new_val = "false" if current == "true" else "true"
            conn.execute("UPDATE users SET vip = ? WHERE user_id = ?", (new_val, int(user_id)))
            conn.commit()
            return new_val

    def reset_passwords_count(self, user_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE users SET passwords_count = 0 WHERE user_id = ?", (int(user_id),))
            conn.commit()

    def compact_events(self, *, keep_last: int = 5000, max_age_days: int = 30) -> int:
        cutoff = int(time.time()) - max_age_days * 86400
        with self._lock, self._connect() as conn:
            before = int(conn.execute("SELECT COUNT(*) FROM admin_events").fetchone()[0])
            conn.execute("DELETE FROM admin_events WHERE created_at < ?", (cutoff,))
            conn.execute(
                """
                DELETE FROM admin_events
                WHERE id NOT IN (SELECT id FROM admin_events ORDER BY created_at DESC, id DESC LIMIT ?)
                """,
                (keep_last,),
            )
            conn.commit()
            after = int(conn.execute("SELECT COUNT(*) FROM admin_events").fetchone()[0])
            return max(0, before - after)

    def get_admin_settings(self) -> dict[str, bool]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM admin_settings").fetchall()
            return {r["key"]: r["value"] == "1" for r in rows}

    def toggle_admin_setting(self, key: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM admin_settings WHERE key = ?", (key,)).fetchone()
            new_val = "0" if (row and row["value"] == "1") else "1"
            conn.execute("INSERT OR REPLACE INTO admin_settings(key, value) VALUES(?, ?)", (key, new_val))
            conn.commit()
            return new_val == "1"


def _normalize_username(username: Optional[str]) -> str:
    if not username:
        return "None"
    username = username.strip()
    if not re.match(r"^[a-zA-Z0-9_]+$", username):
        return "None"
    return username


_db = op_Database()


def get_db() -> op_Database:
    return _db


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
