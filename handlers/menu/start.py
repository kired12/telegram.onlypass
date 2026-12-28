from __future__ import annotations

from datetime import datetime

from aiogram import Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext

from onlypass.core.emojis import mark
from onlypass.core.rich import ActionButton, answer_rich, edit_rich
from onlypass.database.database import op_db_change, op_db_get_value, op_db_register
from .menu import menu_payload

router_menu = Router()


@router_menu.message(Command("start"))
async def hello(message: types.Message, state: FSMContext) -> None:
    if await state.get_state() is not None:
        return

    user_id = message.from_user.id
    username = message.from_user.username
    op_db_register(user_id, username)

    if op_db_get_value(user_id, "first_login") != "never":
        rich_html, fallback_html, buttons = menu_payload()
        await answer_rich(message, rich_html, fallback_html, buttons=buttons)
        return

    rich_html = (
        f"<h2>{mark('error', rich=True)} Вы под угрозой кибератаки!</h2>"
        "<p>Использовать один и тот же пароль на всех сайтах опасно — при утечке одного сервиса пострадают остальные.</p>"
        "<blockquote>Есть простое решение — <b>@OnlyPass_bot</b>: уникальный пароль для каждого сайта по одному вашему ключу.</blockquote>"
    )
    fallback_html = (
        "<b>Ты под угрозой кибератаки!</b> ❌\n\n"
        "Если используешь один пароль для регистрации в каждом сервисе...\n\n"
        "Однако, есть решение — <b>@OnlyPass_bot</b>!"
    )
    buttons = [[ActionButton("Как это работает?", "start_1_OnlyPass", emoji="idea", style="primary")]]
    await answer_rich(message, rich_html, fallback_html, buttons=buttons)


@router_menu.callback_query(lambda c: c.data == "start_1_OnlyPass")
async def callback_start_1(callback_query: types.CallbackQuery) -> None:
    rich_html = (
        f"<h2>{mark('idea', rich=True)} Сайт + шифр = надёжный пароль</h2>"
        "<p>Вы вводите название сервиса, а бот преобразует его по вашему личному <b>9-значному коду конфигурации</b>.</p>"
        "<blockquote>База ваших паролей нигде не хранится — пароль вычисляется заново в любой момент по коду и названию сайта.</blockquote>"
    )
    fallback_html = (
        "<b>Сайт + шифр = хороший пароль!</b>\n\n"
        "Для каждого сайта ты используешь его название в качестве основы "
        "и шифруешь тем способом, что настроишь в боте."
    )
    buttons = [[ActionButton("Настроить мой код", "start_2_OnlyPass", emoji="success", style="success")]]
    if callback_query.message:
        await edit_rich(callback_query.message, rich_html, fallback_html, buttons=buttons)
    await callback_query.answer()


@router_menu.callback_query(lambda c: c.data == "start_2_OnlyPass")
async def callback_start_2(callback_query: types.CallbackQuery) -> None:
    user_id = callback_query.from_user.id
    time_str = datetime.now().strftime("%H:%M %d.%m.%Y")
    op_db_change(user_id, "first_login", time_str)

    rich_html = (
        f"<h2>{mark('edit', rich=True)} Создаём код конфигурации</h2>"
        "<p>Соберите свой уникальный 9-значный код в конструкторе. Он станет вашим единственным мастер-ключом.</p>"
        "<blockquote>Запишите код на бумагу или в надёжное место — бот его не сохраняет!</blockquote>"
    )
    fallback_html = (
        "<b>Давай создадим твой код конфигурации!</b>\n\n"
        "Выпиши код на бумажку или сохрани в надёжном месте 🚨"
    )
    buttons = [[ActionButton("Создать код конфигурации", "create_code_OnlyPass", emoji="add", style="primary")]]
    if callback_query.message:
        await edit_rich(callback_query.message, rich_html, fallback_html, buttons=buttons)
    await callback_query.answer()
