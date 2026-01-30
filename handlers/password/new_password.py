from __future__ import annotations

import re

from aiogram import Router, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup

from database.database import op_db_change, op_db_get_value
from handlers.keyboard import add_menu


router_password = Router()


class Generate(StatesGroup):
    code = State()
    service = State()


STATE_FIRST_MESSAGE_ID = "first_message_id"


def generate_password(service: str, code: str) -> str:
    # Step 1: Process the service name
    service = (service * 4)[:8] if len(service) <= 7 else service[:8]

    # Step 2: Initialize the password with the processed service name
    password_chars = list(service)

    # Step 3: Process the code for transformation
    for i in range(len(password_chars)):
        transformation = int(code[i + 1])  # The code is 9 digits, we start from index 1

        # Use a dictionary to map transformations to functions
        transform_map = {
            0: alphabet_position,
            1: next_letter,
            2: lambda x: next_letter(next_letter(x)),
            3: lambda x: next_letter(next_letter(next_letter(x))),
            4: previous_letter,
            5: lambda x: previous_letter(previous_letter(x)),
            6: lambda x: previous_letter(previous_letter(previous_letter(x))),
        }

        # Apply the transformation based on the code
        if transformation in transform_map:
            password_chars[i] = str(transform_map[transformation](password_chars[i]))

    # Step 4: Adjust the password if code[0] contains '1', '2', or '3'
    password_chars = [char.lower() for char in password_chars]

    # Проверяем код и модифицируем пароль в зависимости от условий
    if code[0] == "1":
        password_chars[0] = password_chars[0].upper()  # Делаем первую букву заглавной
    if code[0] == "2":
        password_chars.append("!")  # Добавляем '!' если второй код равен '2'
    if code[0] == "3":
        password_chars[0] = password_chars[0].upper()  # Делаем первую букву заглавной
        password_chars.append("!")  # Добавляем '!' если первый код равен '3'

    # Объединяем символы в одну строку и возвращаем
    password = "".join(password_chars)
    return password


def next_letter(char: str) -> str:
    """Return the next letter in the alphabet, wrapping around."""
    if char.isalpha():
        return "a" if char.lower() == "z" else chr(ord(char) + 1)
    return char


def previous_letter(char: str) -> str:
    """Return the previous letter in the alphabet, wrapping around."""
    if char.isalpha():
        return "z" if char.lower() == "a" else chr(ord(char) - 1)
    return char


def alphabet_position(char: str) -> int:
    """Return the alphabetical position of the character (1-based) for both English and Russian alphabets."""
    if char.isalpha():
        return ord(char.lower()) - ord("a") + 1
    return -1  # Return -1 if the character is not an alphabetic character


async def _ensure_main_message(callback_query: types.CallbackQuery, state: FSMContext) -> int:
    """Сохраняет и возвращает message_id, который мы редактируем в этом сценарии."""
    data = await state.get_data()
    msg_id = data.get(STATE_FIRST_MESSAGE_ID)
    if isinstance(msg_id, int):
        return msg_id
    await state.update_data({STATE_FIRST_MESSAGE_ID: callback_query.message.message_id})
    return callback_query.message.message_id


@router_password.callback_query(lambda c: c.data == "password_OnlyPass")
async def generate(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() is not None:
        return

    user_id = callback_query.from_user.id
    passwords_count = op_db_get_value(user_id, "passwords_count") or 0
    vip = op_db_get_value(user_id, "VIP")

    try:
        passwords_count_int = int(passwords_count)
    except Exception:
        passwords_count_int = 0

    if passwords_count_int >= 5 and vip != "true":
        await callback_query.answer(
            "Для дальнейшего создания паролей необходим VIP-доступ!", show_alert=True
        )
        return

    msg_id = await _ensure_main_message(callback_query, state)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    keyboard = await add_menu(keyboard)

    await callback_query.message.edit_text(
        text="Пришлите код конфигурации 💬",
        parse_mode="html",
        reply_markup=keyboard,
    )

    await state.set_state(Generate.code)


@router_password.message(Generate.code)
async def save_code(message: types.Message, state: FSMContext) -> None:
    data = await state.get_data()
    main_id = data.get(STATE_FIRST_MESSAGE_ID)

    # Держим чат чистым.
    try:
        await message.delete()
    except Exception:
        pass

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    keyboard = await add_menu(keyboard)

    if not message.text or not re.fullmatch(r"^\d{9}$", message.text.strip()):
        text = "Код не подходит, пришлите его заново!"
        try:
            await message.bot.edit_message_text(
                text=text,
                chat_id=message.chat.id,
                message_id=main_id,
                parse_mode="html",
                reply_markup=keyboard,
            )
        except Exception:
            # Если message_id отсутствует, шлем новое сообщение.
            await message.answer(text=text, reply_markup=keyboard, parse_mode="html")
        return

    code = message.text.strip()
    await state.update_data(code=code)
    await state.set_state(Generate.service)

    await message.bot.edit_message_text(
        text=(
            f"Введенный код конфигурации: <b>{code}</b> 🔑\n\n"
            "Введите название сервиса:"
        ),
        chat_id=message.chat.id,
        message_id=main_id,
        parse_mode="html",
        reply_markup=keyboard,
    )


@router_password.message(Generate.service)
async def save_service_name(message: types.Message, state: FSMContext) -> None:
    data = await state.get_data()
    main_id = data.get(STATE_FIRST_MESSAGE_ID)

    raw_service = message.text or ""

    # Держим чат чистым.
    try:
        await message.delete()
    except Exception:
        pass

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    keyboard = await add_menu(keyboard)

    service = raw_service
    if not service.strip():
        await message.bot.edit_message_text(
            text="Название сервиса не может быть пустым, попробуйте снова.",
            chat_id=message.chat.id,
            message_id=main_id,
            parse_mode="html",
            reply_markup=keyboard,
        )
        return

    await state.update_data(service=service)

    code = data.get("code")
    if not isinstance(code, str) or not re.fullmatch(r"^\d{9}$", code):
        await state.clear()
        await message.bot.edit_message_text(
            text="Ошибка: код конфигурации не был установлен. Нажми /start.",
            chat_id=message.chat.id,
            message_id=main_id,
            parse_mode="html",
            reply_markup=keyboard,
        )
        return

    user_id = message.from_user.id

    # Обновляем счетчик.
    current_count = op_db_get_value(user_id, "passwords_count") or 0
    try:
        new_count = int(current_count) + 1
    except Exception:
        new_count = 1
    op_db_change(user_id, "passwords_count", new_count)

    password = generate_password(service, code)

    await state.clear()

    await message.bot.edit_message_text(
        text=(
            f"Введенный код конфигурации: <b>{code}</b> 🔑\n\n"
            f"Введенное название сервиса: <b>{service}</b>🏷️\n\n"
            f"Ваш пароль: <code>{password}</code> 🔒"
        ),
        chat_id=message.chat.id,
        message_id=main_id,
        parse_mode="html",
        reply_markup=keyboard,
    )
