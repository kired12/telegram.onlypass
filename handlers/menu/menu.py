from __future__ import annotations

from aiogram import Router, types
from aiogram.fsm.context import FSMContext

from database.database import op_db_get_value


router_menu = Router()


@router_menu.callback_query(lambda c: c.data == "menu_OnlyPass")
async def menu(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    # Возврат в меню должен сбросить любой текущий сценарий FSM.
    try:
        await state.clear()
    except Exception:
        pass

    user_id = callback_query.from_user.id
    text, keyboard = await menu_handler(user_id)
    await callback_query.message.edit_text(text=text, parse_mode="HTML", reply_markup=keyboard)


async def menu_handler(user_id: int):
    vip = op_db_get_value(user_id, "VIP")

    if vip == "true":
        buttons = [
            [types.InlineKeyboardButton(text="Сгенерировать пароль 🎰", callback_data="password_OnlyPass")],
            [types.InlineKeyboardButton(text="Новый код конфигурации 🔑", callback_data="create_code_OnlyPass")],
            [
                types.InlineKeyboardButton(text="FAQ 🙋‍♂️", url="https://telegra.ph/Terms-of-Use-i-Otvety-na-voprosy-09-09"),
                types.InlineKeyboardButton(text="Профиль 👤", callback_data="profile_OnlyPass"),
            ],
        ]
    else:
        buttons = [
            [types.InlineKeyboardButton(text="Сгенерировать пароль 🎰", callback_data="password_OnlyPass")],
            [types.InlineKeyboardButton(text="Новый код конфигурации 🔑", callback_data="create_code_OnlyPass")],
            [
                types.InlineKeyboardButton(text="FAQ 🙋‍♂️", url="https://telegra.ph/Terms-of-Use-i-Otvety-na-voprosy-09-09"),
                types.InlineKeyboardButton(text="VIP 😎", callback_data="vip_OnlyPass"),
                types.InlineKeyboardButton(text="Профиль 👤", callback_data="profile_OnlyPass"),
            ],
        ]

    keyboard = types.InlineKeyboardMarkup(inline_keyboard=buttons)
    text = "Добро пожаловать в меню! 👋"
    return text, keyboard
