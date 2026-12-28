from __future__ import annotations

from aiogram import Router, types
from aiogram.fsm.context import FSMContext

from onlypass.core.emojis import mark
from onlypass.core.rich import ActionButton, ButtonRows, e, edit_rich, fmt_plain_time, fmt_tg_time
from onlypass.database.database import get_db

router_menu = Router()


@router_menu.callback_query(lambda c: c.data == "profile_OnlyPass")
async def profile(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() is not None:
        return
    user_id = callback_query.from_user.id
    card = get_db().get_user_card(user_id, events_limit=0)
    u = card["user"] if card else {"passwords_count": 0, "first_login": "never", "first_seen_ts": 0, "total_actions": 0}

    pw_count = int(u.get("passwords_count") or 0)
    first_ts = int(u.get("first_seen_ts") or 0)
    first_str = u.get("first_login") or "—"
    total_acts = int(u.get("total_actions") or 0)

    rich_html = (
        f"<h2>{mark('report', rich=True)} Профиль</h2>"
        "<table compact striped>"
        f"<tr><th>Сгенерировано паролей</th><td><b>{pw_count}</b></td></tr>"
        f"<tr><th>Первый вход</th><td>{fmt_tg_time(first_ts) if first_ts else e(first_str)}</td></tr>"
        f"<tr><th>Всего действий</th><td>{total_acts}</td></tr>"
        "<tr><th>Доступ</th><td><b>Безлимитный</b> ✅</td></tr>"
        "</table>"
    )
    fallback_html = (
        f"{mark('report')} <b>Профиль</b>\n\n"
        f"🔑 Сгенерировано паролей: <b>{pw_count}</b>\n"
        f"⏰ Первый вход: <b>{fmt_plain_time(first_ts) if first_ts else e(first_str)}</b>\n"
        f"✅ Доступ: <b>Безлимитный</b>"
    )
    buttons: ButtonRows = [
        [ActionButton("Сгенерировать пароль", "password_OnlyPass", emoji="edit", style="primary")],
        [ActionButton("В меню", "menu_OnlyPass", emoji="archive")],
    ]
    if callback_query.message:
        await edit_rich(callback_query.message, rich_html, fallback_html, buttons=buttons)
    await callback_query.answer()
