from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault

from onlypass.config import load_settings
from onlypass.core.telemetry import TelemetryMiddleware
from onlypass.handlers import echo
from onlypass.handlers.admin import panel as admin_panel
from onlypass.handlers.menu import menu, profile, start
from onlypass.handlers.password import new_configuration, new_password

_dispatcher: Dispatcher | None = None


def _is_notify_startup_enabled() -> bool:
    manifest_path = Path(__file__).resolve().parent / "bot.manifest.json"
    if manifest_path.exists():
        try:
            import json
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if "notifyStartup" in data:
                return bool(data["notifyStartup"])
        except Exception:
            pass
    return True


async def _notify_startup(bot: Bot) -> None:
    if not _is_notify_startup_enabled():
        return
    admin_ids = load_settings().admin_ids
    try:
        from onlypass.database.database import op_db_load
        users_data = op_db_load() or {}
        total_users = len(users_data)
        passwords_count = sum(int(u.get("passwords_count") or 0) for u in users_data.values() if isinstance(u, dict))

        text = (
            "🔐 <b>OnlyPass запущен</b>\n\n"
            f"👥 Пользователей: <b>{total_users}</b>\n"
            f"🔑 Сгенерировано паролей: <b>{passwords_count}</b>"
        )
    except Exception as err:
        logging.warning("Ошибка сбора метрик для startup notification onlypass: %s", err)
        text = "🔐 <b>OnlyPass запущен</b>"

    for admin_id in admin_ids:
        with contextlib.suppress(Exception):
            await bot.send_message(admin_id, text, parse_mode="HTML")


async def _sync_bot_profiles(bot: Bot) -> None:
    public_cmds = [BotCommand(command="start", description="Открыть меню")]
    with contextlib.suppress(Exception):
        await bot.set_my_commands(public_cmds, scope=BotCommandScopeDefault())
        await bot.set_my_short_description(
            "Генератор уникальных паролей для каждого сервиса без хранения базы. Подробнее: onlypass.kired.media"
        )
        await bot.set_my_description(
            "OnlyPass создаёт уникальный пароль для любого сайта по вашему 9-значному коду конфигурации и не хранит ваши пароли на сервере. Бесплатно и без ограничений."
        )

    admin_cmds = [
        BotCommand(command="start", description="Открыть меню"),
        BotCommand(command="admin", description="Админ-панель"),
        BotCommand(command="admin_find", description="Найти пользователя"),
    ]
    for admin_id in load_settings().admin_ids:
        with contextlib.suppress(Exception):
            await bot.set_my_commands(admin_cmds, scope=BotCommandScopeChat(chat_id=admin_id))


def dispatcher() -> Dispatcher:
    global _dispatcher
    if _dispatcher is None:
        _dispatcher = Dispatcher()
        _dispatcher.update.outer_middleware(TelemetryMiddleware())
        routers = (
            admin_panel.router_admin,
            new_configuration.router_password,
            new_password.router_password,
            start.router_menu,
            menu.router_menu,
            profile.router_menu,
            echo.echo_router,
        )
        for r in routers:
            r._parent_router = None
        _dispatcher.include_routers(*routers)
    return _dispatcher


async def main() -> None:
    settings = load_settings()

    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    bot = Bot(token=settings.bot_token)
    dp = dispatcher()

    await bot.delete_webhook(drop_pending_updates=False)
    await _sync_bot_profiles(bot)
    notify_task = asyncio.create_task(_notify_startup(bot))
    try:
        await dp.start_polling(bot, handle_signals=False, close_bot_session=True)
    finally:
        notify_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await notify_task
        await bot.session.close()


async def supervisor_main() -> None:
    await main()


if __name__ == "__main__":
    asyncio.run(main())
