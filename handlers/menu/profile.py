from __future__ import annotations

from aiogram import Router, types
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardMarkup

from database.database import op_db_get_value
from handlers.keyboard import add_menu


router_menu = Router()


@router_menu.callback_query(lambda c: c.data == "profile_OnlyPass")
async def profile(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() is not None:
        return
    user_id = callback_query.from_user.id
    text, keyboard = await profile_handler(user_id)
    await callback_query.message.edit_text(text=text, parse_mode="html", reply_markup=keyboard)


async def profile_handler(user_id: int):
    passwords_count = op_db_get_value(user_id, "passwords_count")
    vip = op_db_get_value(user_id, "VIP")

    if vip in {"false", "refund", None}:
        vip_text = "Нет 😢"
    else:
        vip_text = "Есть! Спасибо за поддержку 🤩"

    first_login = op_db_get_value(user_id, "first_login") or "never"

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    keyboard = await add_menu(keyboard)

    text = (
        f"<b>Сгенерировано паролей:</b> {passwords_count} 🎰\n"
        f"<b>Наличие VIP: </b>{vip_text}\n"
        f"<b>Первый вход: </b>{first_login} ⏰"
    )
    return text, keyboard
