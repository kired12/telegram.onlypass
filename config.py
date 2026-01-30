"""Конфигурация проекта.

- Загружает переменные окружения из ОС.
- Опционально подхватывает локальный .env (без внешних зависимостей).

Не коммитьте реальные секреты в GitHub.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(dotenv_path: Path) -> None:
    """Мини-лоадер для .env.

    Поддерживает строки вида:
      KEY=value
      KEY="value with spaces"

    Игнорирует пустые строки и комментарии, начинающиеся с '#'.
    """
    if not dotenv_path.exists() or not dotenv_path.is_file():
        return

    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        # Не перезаписываем уже заданные переменные окружения.
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Settings:
    bot_token: str
    db_path: str
    log_level: str = "INFO"


def load_settings() -> Settings:
    # Пробуем загрузить .env из корня проекта (та же папка, что и этот файл).
    project_root = Path(__file__).resolve().parent
    _load_dotenv(project_root / ".env")

    bot_token = os.environ.get("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError(
            "BOT_TOKEN is not set. Create a .env file or export BOT_TOKEN in your environment."
        )

    db_path = os.environ.get("ONLYPASS_DB_PATH", "").strip()
    if not db_path:
        db_path = str(project_root / "database" / "onlypass.db")

    log_level = os.environ.get("LOG_LEVEL", "INFO").strip().upper() or "INFO"

    return Settings(bot_token=bot_token, db_path=db_path, log_level=log_level)
