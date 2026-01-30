from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


async def add_menu(keyboard: InlineKeyboardMarkup) -> InlineKeyboardMarkup:
    """Добавляет кнопку «В меню» к любой inline-клавиатуре."""
    new_button = InlineKeyboardButton(text="В меню 🔙", callback_data="menu_OnlyPass")
    return InlineKeyboardMarkup(inline_keyboard=keyboard.inline_keyboard + [[new_button]])
