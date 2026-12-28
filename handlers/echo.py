from __future__ import annotations

from aiogram import F, Router, types

from onlypass.core.emojis import mark
from onlypass.core.rich import ActionButton, answer_rich

echo_router = Router()


async def _reply_hint(message: types.Message, text: str) -> None:
    if message.chat.type != "private":
        return
    rich_html = (
        f"<h3>{mark('idea', rich=True)} Не совсем понял</h3>"
        f"<p>{text}</p>"
    )
    await answer_rich(
        message,
        rich_html,
        f"{text}\n\nНажмите /start или откройте меню.",
        buttons=[[ActionButton("Открыть меню", "menu_OnlyPass", emoji="report", style="primary")]],
    )


@echo_router.message(F.text)
async def echo_text(message: types.Message) -> None:
    await _reply_hint(message, "Выберите действие в меню или нажмите /start.")


@echo_router.message(F.sticker)
async def echo_sticker(message: types.Message) -> None:
    await _reply_hint(message, "Крутой стикер! Но чтобы сгенерировать пароль, откройте меню.")


@echo_router.message(F.photo)
async def echo_image(message: types.Message) -> None:
    await _reply_hint(message, "Я не умею распознавать изображения — воспользуйтесь меню ниже.")


@echo_router.message(F.voice)
async def echo_voice(message: types.Message) -> None:
    await _reply_hint(message, "Голосовые пока не поддерживаются — воспользуйтесь меню ниже.")
