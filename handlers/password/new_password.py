from __future__ import annotations

import re

from aiogram import Router, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from onlypass.core.emojis import mark
from onlypass.core.rich import ActionButton, ButtonRows, e, edit_rich, send_rich
from onlypass.core.telemetry import track_event
from onlypass.database.database import op_db_change, op_db_get_value

router_password = Router()


class Generate(StatesGroup):
    code = State()
    service = State()


STATE_FIRST_MESSAGE_ID = "first_message_id"


def generate_password(service: str, code: str) -> str:
    service = (service * 4)[:8] if len(service) <= 7 else service[:8]
    password_chars = list(service)

    for i in range(len(password_chars)):
        transformation = int(code[i + 1])
        transform_map = {
            0: alphabet_position,
            1: next_letter,
            2: lambda x: next_letter(next_letter(x)),
            3: lambda x: next_letter(next_letter(next_letter(x))),
            4: previous_letter,
            5: lambda x: previous_letter(previous_letter(x)),
            6: lambda x: previous_letter(previous_letter(previous_letter(x))),
        }
        if transformation in transform_map:
            password_chars[i] = str(transform_map[transformation](password_chars[i]))

    password_chars = [char.lower() for char in password_chars]
    if code[0] == "1":
        password_chars[0] = password_chars[0].upper()
    if code[0] == "2":
        password_chars.append("!")
    if code[0] == "3":
        password_chars[0] = password_chars[0].upper()
        password_chars.append("!")

    return "".join(password_chars)


def next_letter(char: str) -> str:
    if char.isalpha():
        return "a" if char.lower() == "z" else chr(ord(char) + 1)
    return char


def previous_letter(char: str) -> str:
    if char.isalpha():
        return "z" if char.lower() == "a" else chr(ord(char) - 1)
    return char


def alphabet_position(char: str) -> int:
    if char.isalpha():
        return ord(char.lower()) - ord("a") + 1
    return -1


async def _ensure_main_message(callback_query: types.CallbackQuery, state: FSMContext) -> int:
    data = await state.get_data()
    msg_id = data.get(STATE_FIRST_MESSAGE_ID)
    if isinstance(msg_id, int):
        return msg_id
    await state.update_data({STATE_FIRST_MESSAGE_ID: callback_query.message.message_id})
    return callback_query.message.message_id


async def _edit_or_send_rich(
    message: types.Message,
    main_id: int | None,
    rich_html: str,
    fallback_html: str,
    buttons: ButtonRows,
) -> None:
    if isinstance(main_id, int):
        stub = message.model_copy(update={"message_id": main_id})
        try:
            await edit_rich(stub, rich_html, fallback_html, buttons=buttons)
            return
        except Exception:
            pass
    await send_rich(message.bot, message.chat.id, rich_html, fallback_html, buttons=buttons)


@router_password.callback_query(lambda c: c.data == "password_OnlyPass")
async def generate(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() is not None:
        return

    await _ensure_main_message(callback_query, state)
    rich_html = (
        f"<h2>{mark('edit', rich=True)} Шаг 1 из 2 · Код конфигурации</h2>"
        "<p>Пришлите ваш <b>9-значный код конфигурации</b> (только цифры).</p>"
        "<blockquote>Нет кода? Вернитесь в меню и создайте его в конструкторе.</blockquote>"
    )
    fallback_html = "Пришлите код конфигурации (9 цифр) 💬"
    buttons = [[ActionButton("В меню", "menu_OnlyPass", emoji="archive")]]

    if callback_query.message:
        await edit_rich(callback_query.message, rich_html, fallback_html, buttons=buttons)
    await state.set_state(Generate.code)
    await callback_query.answer()


@router_password.message(Generate.code)
async def save_code(message: types.Message, state: FSMContext) -> None:
    data = await state.get_data()
    main_id = data.get(STATE_FIRST_MESSAGE_ID)

    try:
        await message.delete()
    except Exception:
        pass

    buttons = [[ActionButton("В меню", "menu_OnlyPass", emoji="archive")]]

    if not message.text or not re.fullmatch(r"^\d{9}$", message.text.strip()):
        rich_html = (
            f"<h2>{mark('error', rich=True)} Неверный формат кода</h2>"
            "<p>Код должен состоять ровно из <b>9 цифр</b>. Пришлите его ещё раз.</p>"
        )
        await _edit_or_send_rich(message, main_id, rich_html, "Код не подходит, пришлите 9 цифр заново!", buttons)
        return

    code = message.text.strip()
    await state.update_data(code=code)
    await state.set_state(Generate.service)

    rich_html = (
        f"<h2>{mark('edit', rich=True)} Шаг 2 из 2 · Сервис</h2>"
        f"<table compact striped><tr><th>Код</th><td><code>{e(code)}</code></td></tr></table>"
        "<p>Теперь введите <b>название сервиса</b> (например: <code>google</code> или <code>github</code>):</p>"
    )
    fallback_html = f"Введенный код конфигурации: <b>{e(code)}</b> 🔑\n\nВведите название сервиса:"
    await _edit_or_send_rich(message, main_id, rich_html, fallback_html, buttons)


@router_password.message(Generate.service)
async def save_service_name(message: types.Message, state: FSMContext) -> None:
    data = await state.get_data()
    main_id = data.get(STATE_FIRST_MESSAGE_ID)
    raw_service = message.text or ""

    try:
        await message.delete()
    except Exception:
        pass

    menu_buttons = [[ActionButton("В меню", "menu_OnlyPass", emoji="archive")]]
    service = raw_service.strip()

    if not service:
        rich_html = (
            f"<h2>{mark('error', rich=True)} Пустое название</h2>"
            "<p>Название сервиса не может быть пустым, попробуйте снова.</p>"
        )
        await _edit_or_send_rich(message, main_id, rich_html, "Название сервиса не может быть пустым.", menu_buttons)
        return

    code = data.get("code")
    if not isinstance(code, str) or not re.fullmatch(r"^\d{9}$", code):
        await state.clear()
        rich_html = (
            f"<h2>{mark('error', rich=True)} Код не найден</h2>"
            "<p>Сессия сброшена — нажмите «В меню» и начните заново.</p>"
        )
        await _edit_or_send_rich(message, main_id, rich_html, "Ошибка: код не установлен. Нажми /start.", menu_buttons)
        return

    user_id = message.from_user.id
    current_count = op_db_get_value(user_id, "passwords_count") or 0
    try:
        new_count = int(current_count) + 1
    except Exception:
        new_count = 1
    op_db_change(user_id, "passwords_count", new_count)

    password = generate_password(raw_service, code)

    await track_event(
        bot=message.bot,
        user=message.from_user,
        screen="Генерация пароля",
        action="generate_password",
        status="ok",
        summary=f"Пароль №{new_count}",
        meta={"count": new_count, "service_len": len(service)},
    )
    await state.clear()

    rich_html = (
        f"<h2>{mark('success', rich=True)} Пароль готов</h2>"
        "<table compact striped>"
        f"<tr><th>Код</th><td><code>{e(code)}</code></td></tr>"
        f"<tr><th>Сервис</th><td><b>{e(service)}</b></td></tr>"
        f"<tr><th>Пароль</th><td><code>{e(password)}</code></td></tr>"
        "</table>"
        "<blockquote>Нигде не сохраняйте этот пароль в открытом виде — вы всегда сможете получить его заново по коду.</blockquote>"
    )
    fallback_html = (
        f"🔑 Код: <b>{e(code)}</b>\n"
        f"🏷 Сервис: <b>{e(service)}</b>\n"
        f"🔒 Ваш пароль: <code>{e(password)}</code>"
    )
    result_buttons: ButtonRows = [
        [ActionButton("Скопировать пароль", emoji="note", style="success", copy_text=password)],
        [
            ActionButton("Ещё пароль", "password_OnlyPass", emoji="edit", style="primary"),
            ActionButton("В меню", "menu_OnlyPass", emoji="archive"),
        ],
    ]
    await _edit_or_send_rich(message, main_id, rich_html, fallback_html, result_buttons)
