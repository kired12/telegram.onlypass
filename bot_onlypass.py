from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher

from config import load_settings
from handlers import echo
from handlers.password import new_configuration, new_password
from handlers.menu import menu, profile, start, vip


async def main() -> None:
    settings = load_settings()

    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    bot = Bot(token=settings.bot_token)
    dp = Dispatcher()

    dp.include_routers(new_configuration.router_password, new_password.router_password)
    dp.include_routers(start.router_menu, menu.router_menu, profile.router_menu, vip.router_menu)
    dp.include_router(echo.echo_router)

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
