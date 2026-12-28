from __future__ import annotations

from aiogram import Router, types
from aiogram.fsm.context import FSMContext

from onlypass.core.emojis import mark
from onlypass.core.rich import ActionButton, ButtonRows, edit_rich

router_menu = Router()

FAQ_URL = "https://onlypass.kired.media"


def menu_payload() -> tuple[str, str, ButtonRows]:
    rich_html = (
        f"<h2>{mark('idea', rich=True)} OnlyPass · Главное меню</h2>"
        "<p>Создавайте уникальные и надёжные пароли для каждого сервиса без хранения базы паролей.</p>"
        "<details><summary>Как это работает?</summary>"
        "<p>1. Настройте свой <b>9-значный код конфигурации</b>.<br>"
        "2. Введите название сайта — бот зашифрует его по вашему ключу.<br>"
        "3. Один и тот же сайт и код всегда дают одинаковый пароль.</p></details>"
    )
    fallback_html = (
        "🔐 <b>OnlyPass · Главное меню</b>\n\n"
        "Создавайте уникальные пароли для каждого сервиса по вашему 9-значному коду конфигурации."
    )
    buttons: ButtonRows = [
        [ActionButton("Сгенерировать пароль", "password_OnlyPass", emoji="edit", style="primary")],
        [ActionButton("Новый код конфигурации", "create_code_OnlyPass", emoji="add", style="success")],
        [
            ActionButton("FAQ / Сайт", url=FAQ_URL, emoji="note"),
            ActionButton("Профиль", "profile_OnlyPass", emoji="report"),
        ],
        [ActionButton("Поделиться ботом", emoji="notification", switch_inline_query="Генератор надёжных паролей без хранения базы — @OnlyPass_bot")],
    ]
    return rich_html, fallback_html, buttons


@router_menu.callback_query(lambda c: c.data == "menu_OnlyPass")
async def menu(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    try:
        await state.clear()
    except Exception:
        pass

    rich_html, fallback_html, buttons = menu_payload()
    if callback_query.message:
        await edit_rich(callback_query.message, rich_html, fallback_html, buttons=buttons)
    await callback_query.answer()
