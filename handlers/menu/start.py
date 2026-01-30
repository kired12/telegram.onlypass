from __future__ import annotations

from datetime import datetime

from aiogram import Router, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.fsm.context import FSMContext

from database.database import op_db_change, op_db_get_value, op_db_register
from .menu import menu_handler


router_menu = Router()


@router_menu.message(Command("start"))
async def hello(message: types.Message, state: FSMContext) -> None:
    if await state.get_state() is not None:
        return

    user_id = message.from_user.id
    username = message.from_user.username
    op_db_register(user_id, username)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Как это работает? 🧐", callback_data="start_1_OnlyPass")]])

    if op_db_get_value(user_id, "first_login") != "never":
        text, menu_keyboard = await menu_handler(user_id)
        await message.answer(text=text, reply_markup=menu_keyboard, parse_mode="HTML")
    else:
        await message.answer(
            text=(
                "<b>Ты под угрозой кибератаки!</b> ❌\n\n"
                "Если используешь один пароль для регистрации в каждом сервисе...\n\n"
                "Однако, есть решение - <b>@OnlyPass_bot</b>!"
            ),
            reply_markup=keyboard,
            parse_mode="HTML",
        )


@router_menu.callback_query(lambda c: c.data == "start_1_OnlyPass")
async def callback_start_1(callback_query: types.CallbackQuery) -> None:
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Да, давай подробнее! 😼", callback_data="start_2_OnlyPass")]])
    text = (
        "<b>Сайт + шифр = хороший пароль!</b>\n\n"
        "Для каждого сайта ты используешь его название в качестве основы для пароля "
        "и шифруешь его тем способом, что ты сам настроишь в Боте. "
        "Все, что требуется от тебя - создать, а затем запомнить код конфигурации.\n\n"
        "Звучит интересно?"
    )
    await callback_query.message.edit_text(text=text, parse_mode="HTML", reply_markup=keyboard)


@router_menu.callback_query(lambda c: c.data == "start_2_OnlyPass")
async def callback_start_2(callback_query: types.CallbackQuery) -> None:
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Создать код конфигурации 🔑", callback_data="create_code_OnlyPass")]])

    text = (
        "<b>Давай создадим твой код конфигурации, который и станет твоим единственным паролем! </b>\n\n"
        "Лучше всего будет выписать код на бумажку и сохранить в надежном месте, "
        "чтобы никакие хакеры уж точно не смогли тебя взломать! 🚨"
    )

    user_id = callback_query.from_user.id
    time_str = datetime.now().strftime("%H:%M %d.%m.%Y")
    op_db_change(user_id, "first_login", time_str)
    await callback_query.message.edit_text(text=text, parse_mode="HTML", reply_markup=keyboard)
