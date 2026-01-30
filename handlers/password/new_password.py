from __future__ import annotations

import base64
import hashlib
import hmac
import re
import string
from urllib.parse import urlparse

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


def _normalize_service_name(service: str) -> str:
    service = service.strip()
    if not service:
        return ""

    # Если пользователь вставил URL, вытаскиваем хост.
    try:
        parsed = urlparse(service if "://" in service else f"https://{service}")
        host = parsed.netloc or parsed.path
    except Exception:
        host = service

    host = host.strip().lower()
    # Удаляем типовые префиксы.
    for prefix in ("www.", "m."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    # Делаем коротким и стабильным.
    host = re.sub(r"\s+", "", host)
    return host[:128]


def _get_policy_from_code(code: str) -> dict[str, bool]:
    # Код состоит из 9 цифр: первая цифра задает простые переключатели вывода.
    # 0 - ничего, 1 - первая заглавная, 2 - добавить '!', 3 - оба варианта
    first = code[0]
    return {
        "capitalize_first": first in {"1", "3"},
        "append_bang": first in {"2", "3"},
    }


def generate_password(service: str, code: str, length: int = 16) -> str:
    """Детерминированный генератор паролей.

    Использует HMAC-SHA256(code, normalized_service) и преобразует результат в
    пароль с нижним/верхним регистром, цифрами и символами.

    Первая цифра 9-значного кода конфигурации служит простым переключателем
    политики (заглавная первая / добавить '!').
    """
    service_norm = _normalize_service_name(service)
    if not service_norm:
        return ""

    # HMAC-хэш с ключом.
    digest = hmac.new(code.encode("utf-8"), service_norm.encode("utf-8"), hashlib.sha256).digest()

    # Разворачиваем до достаточного числа байт для нужной длины.
    material = digest
    while len(material) < 64:
        material += hashlib.sha256(material).digest()

    # Наборы символов
    lowers = string.ascii_lowercase
    uppers = string.ascii_uppercase
    digits = string.digits
    symbols = "!@#$%^&*-_"
    all_chars = lowers + uppers + digits + symbols

    # Детерминированно обеспечиваем нужные классы символов.
    out = []
    out.append(lowers[material[0] % len(lowers)])
    out.append(uppers[material[1] % len(uppers)])
    out.append(digits[material[2] % len(digits)])
    out.append(symbols[material[3] % len(symbols)])

    for i in range(4, length):
        out.append(all_chars[material[i] % len(all_chars)])

    password = "".join(out)

    policy = _get_policy_from_code(code)
    if policy["capitalize_first"]:
        password = password[0].upper() + password[1:]
    if policy["append_bang"]:
        password += "!"

    return password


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

    raw_service = (message.text or "").strip()

    # Держим чат чистым.
    try:
        await message.delete()
    except Exception:
        pass

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    keyboard = await add_menu(keyboard)

    service = _normalize_service_name(raw_service)
    if not service:
        await message.bot.edit_message_text(
            text="Название сервиса не может быть пустым, попробуйте снова.",
            chat_id=message.chat.id,
            message_id=main_id,
            parse_mode="html",
            reply_markup=keyboard,
        )
        return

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
