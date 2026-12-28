"""Конфигурация проекта.

- Загружает переменные окружения из ОС.
- Опционально подхватывает локальный .env (без внешних зависимостей).

Не коммитьте реальные секреты в GitHub.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ADMIN_IDS: tuple[int, ...] = ()


def _load_dotenv(dotenv_path: Path) -> dict[str, str]:
    """Мини-лоадер для .env."""
    if not dotenv_path.exists() or not dotenv_path.is_file():
        return {}

    values: dict[str, str] = {}
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _parse_admin_ids(raw: str | None) -> tuple[int, ...]:
    if not raw or not raw.strip():
        return DEFAULT_ADMIN_IDS
    result: list[int] = []
    for part in raw.replace(';', ',').split(','):
        item = part.strip()
        if not item.isascii() or not item.isdecimal() or len(item) > 16:
            return DEFAULT_ADMIN_IDS
        uid = int(item)
        if uid <= 0 or uid >= 2**52:
            return DEFAULT_ADMIN_IDS
        if uid not in result:
            result.append(uid)
    return tuple(result)


@dataclass(frozen=True)
class Settings:
    bot_token: str
    db_path: str
    log_level: str = "INFO"
    admin_ids: tuple[int, ...] = DEFAULT_ADMIN_IDS


def load_settings() -> Settings:
    project_root = Path(__file__).resolve().parent
    env = {**os.environ, **_load_dotenv(project_root / ".env")}

    bot_token = env.get("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError(
            "BOT_TOKEN is not set. Create a .env file or export BOT_TOKEN in your environment."
        )

    db_path = env.get("ONLYPASS_DB_PATH", "").strip()
    if not db_path:
        db_path = str(project_root / "database" / "onlypass.db")
    elif not Path(db_path).expanduser().is_absolute():
        db_path = str(project_root / Path(db_path).expanduser())

    log_level = env.get("LOG_LEVEL", "INFO").strip().upper() or "INFO"
    admin_ids = _parse_admin_ids(env.get("ADMIN_IDS"))

    return Settings(bot_token=bot_token, db_path=db_path, log_level=log_level, admin_ids=admin_ids)
