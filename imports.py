"""Модуль обратной совместимости.

Изначально проект полагался на динамические импорты через `exec()` и
зашитый токен бота. Ради безопасности и сопровождаемости токен теперь
берется из переменных окружения через `config.load_settings()`.

Новый код не должен использовать этот модуль.
"""

from __future__ import annotations

from aiogram import Bot

from onlypass.config import load_settings


# Держим единый экземпляр бота для старых импортов.
_settings = load_settings()
bot_OnlyPass = Bot(token=_settings.bot_token)

# Устаревшие поля оставлены, чтобы не было ошибок, если кто-то еще их импортирует.
imports_global: list[str] = []
imports_local: list[str] = []
imports: list[str] = []
