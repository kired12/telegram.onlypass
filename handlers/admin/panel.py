"""Единая Rich-админка (/admin) для OnlyPass."""

from __future__ import annotations

import json
import math
from typing import Any

from aiogram import F, Router, types
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from onlypass.config import load_settings
from onlypass.core.emojis import mark
from onlypass.core.rich import (
    ActionButton,
    ButtonRows,
    answer_rich,
    e,
    edit_rich,
    fmt_plain_time,
    fmt_tg_time,
)
from onlypass.database.database import get_db

router_admin = Router()


class AdminFindState(StatesGroup):
    query = State()


class IsAdmin(BaseFilter):
    async def __call__(self, event: types.Message | types.CallbackQuery) -> bool:
        user = event.from_user
        return bool(user and user.id in load_settings().admin_ids)


def _user_label(uid: int | str, username: str | None, fullname: str | None = None, *, rich: bool = True) -> str:
    uname = username if username and username != "None" else None
    name = (fullname or "").strip()
    display = f"@{uname}" if uname else (name or f"id:{uid}")
    if rich:
        return f'<a href="tg://user?id={e(uid)}">{e(display)}</a>'
    return e(display)


def _status_badge(status: str, *, rich: bool = True) -> str:
    if status == "error":
        return mark("error", rich=rich)
    if status == "warn":
        return mark("waiting", rich=rich)
    return mark("success", rich=rich)


def _render_dashboard() -> tuple[str, str, ButtonRows]:
    db = get_db()
    st = db.get_dashboard_stats()
    settings_map = db.get_admin_settings()
    w24, w7d, wall = st["w24"], st["w7d"], st["wall"]

    rich_rows = (
        f"<tr><th>Показатель</th><th>24ч</th><th>7д</th><th>Всего</th></tr>"
        f"<tr><td>Активных</td><td>{w24['active_users']}</td><td>{w7d['active_users']}</td><td>{st['total_users']}</td></tr>"
        f"<tr><td>Новых</td><td>{w24['new_users']}</td><td>{w7d['new_users']}</td><td>{st['total_users']}</td></tr>"
        f"<tr><td>Паролей</td><td>{w24['generations']}</td><td>{w7d['generations']}</td><td>{st['total_passwords']}</td></tr>"
        f"<tr><td>Ошибок</td><td>{w24['errors']}</td><td>{w7d['errors']}</td><td>{wall['errors']}</td></tr>"
    )

    recent_rich = []
    recent_plain = []
    for ev in st["recent"]:
        badge = _status_badge(ev["status"], rich=True)
        who = _user_label(ev["user_id"], ev["username"], ev["fullname"], rich=True)
        where = e(ev["screen"] or "—")
        what = e(ev["summary"] or ev["action"])
        when = fmt_tg_time(ev["created_at"])
        recent_rich.append(f"<li>{badge} {who} · <i>{where}</i> → <b>{what}</b> · {when}</li>")

        p_badge = _status_badge(ev["status"], rich=False)
        p_who = _user_label(ev["user_id"], ev["username"], ev["fullname"], rich=False)
        recent_plain.append(f"• {p_badge} {p_who} [{where}] → {what} ({fmt_plain_time(ev['created_at'])})")

    alerts_on = [
        lbl for key, lbl in (("notify_error", "Ошибки"), ("notify_new_user", "Новые"))
        if settings_map.get(key)
    ]
    alerts_str = ", ".join(alerts_on) if alerts_on else "выкл"

    rich_html = (
        f"<h2>{mark('report', rich=True)} OnlyPass · Админ-панель</h2>"
        f"<table compact striped>{rich_rows}</table>"
        f"<h3>{mark('time', rich=True)} Последние действия</h3>"
        + (f"<ul>{''.join(recent_rich)}</ul>" if recent_rich else "<p>Событий пока нет.</p>")
        + f"<blockquote>Событий в журнале: <b>{st['total_events']}</b> · Алерты: <b>{e(alerts_str)}</b></blockquote>"
    )

    fallback_html = (
        f"{mark('report')} <b>OnlyPass · Админ-панель</b>\n\n"
        f"👥 Юзеры: <b>{st['total_users']}</b> | 24ч: +{w24['new_users']} / акт: {w24['active_users']}\n"
        f"🔑 Пароли: <b>{st['total_passwords']}</b> (24ч: {w24['generations']}, 7д: {w7d['generations']})\n"
        f"⚠️ Ошибки 24ч/7д: {w24['errors']} / {w7d['errors']}\n\n"
        f"<b>Последние действия:</b>\n" + ("\n".join(recent_plain) if recent_plain else "Пока пусто.")
    )

    buttons: ButtonRows = [
        [
            ActionButton("Лента событий", "adm:feed:all:0", emoji="note", style="primary"),
            ActionButton("Пользователи", "adm:users:act:0", emoji="search"),
        ],
        [
            ActionButton("Ошибки", "adm:feed:err:0", emoji="error", style="danger" if w24["errors"] else None),
            ActionButton("Найти юзера", "adm:find", emoji="search"),
        ],
        [
            ActionButton("Уведомления", "adm:set", emoji="notification"),
            ActionButton("Обновить", "adm:home", emoji="time", style="success"),
        ],
    ]
    return rich_html, fallback_html, buttons


def _render_feed(filter_kind: str, page: int) -> tuple[str, str, ButtonRows]:
    db = get_db()
    per_page = 8
    rows, total = db.get_events(filter_kind=filter_kind, limit=per_page, offset=page * per_page)
    pages = max(1, math.ceil(total / per_page))
    page = max(0, min(page, pages - 1))

    titles = {
        "all": "Все события",
        "biz": "Целевые действия",
        "screen": "Экраны и навигация",
        "err": "Ошибки",
    }
    title = titles.get(filter_kind, "События")

    table_rows = ["<tr><th>Кто</th><th>Где</th><th>Что</th><th>Когда</th></tr>"]
    details_blocks = []
    plain_lines = [f"{mark('note')} <b>{e(title)}</b> (стр. {page + 1}/{pages}, всего {total})", ""]

    for ev in rows:
        badge = _status_badge(ev["status"], rich=True)
        who = _user_label(ev["user_id"], ev["username"], ev["fullname"], rich=True)
        where = e(ev["screen"] or "—")
        what = e(ev["summary"] or ev["action"])
        when = fmt_tg_time(ev["created_at"])
        table_rows.append(f"<tr><td>{badge} {who}</td><td>{where}</td><td>{what}</td><td>{when}</td></tr>")

        p_who = _user_label(ev["user_id"], ev["username"], ev["fullname"], rich=False)
        plain_lines.append(f"• {_status_badge(ev['status'], rich=False)} {p_who} | {where} → {what} | {fmt_plain_time(ev['created_at'])}")

        try:
            meta = json.loads(ev.get("meta_json") or "{}")
        except Exception:
            meta = {}
        if ev["status"] == "error" or meta:
            err_txt = meta.get("error") or json.dumps(meta, ensure_ascii=False)
            if err_txt and err_txt != "{}":
                details_blocks.append(f"<b>#{ev['id']}</b> ({p_who}): <code>{e(err_txt[:220])}</code>")

    table_html = f"<table compact striped>{''.join(table_rows)}</table>" if rows else "<p>По этому фильтру событий нет.</p>"
    det_html = (
        f"<details><summary>Подробности и метаданные ({len(details_blocks)})</summary>"
        + "".join(f"<p>{d}</p>" for d in details_blocks[:6])
        + "</details>"
        if details_blocks else ""
    )

    rich_html = (
        f"<h2>{mark('note', rich=True)} {e(title)}</h2>"
        f"<p>Страница <b>{page + 1}/{pages}</b> · Всего записей: <b>{total}</b></p>"
        f"{table_html}{det_html}"
    )
    fallback_html = "\n".join(plain_lines)

    nav_row: list[ActionButton] = []
    if page > 0:
        nav_row.append(ActionButton("◀️ Назад", f"adm:feed:{filter_kind}:{page - 1}"))
    nav_row.append(ActionButton("Обновить", f"adm:feed:{filter_kind}:{page}", emoji="time"))
    if page + 1 < pages:
        nav_row.append(ActionButton("Вперёд ▶️", f"adm:feed:{filter_kind}:{page + 1}"))

    buttons: ButtonRows = [
        [
            ActionButton("Все", "adm:feed:all:0", style="primary" if filter_kind == "all" else None),
            ActionButton("Действия", "adm:feed:biz:0", style="primary" if filter_kind == "biz" else None),
            ActionButton("Экраны", "adm:feed:screen:0", style="primary" if filter_kind == "screen" else None),
        ],
        [
            ActionButton("Ошибки", "adm:feed:err:0", style="danger" if filter_kind == "err" else None),
        ],
        nav_row,
        [ActionButton("В дашборд", "adm:home", emoji="report")],
    ]
    return rich_html, fallback_html, buttons


def _render_users(sort_by: str, page: int) -> tuple[str, str, ButtonRows]:
    db = get_db()
    per_page = 6
    rows, total = db.get_users(sort_by=sort_by, limit=per_page, offset=page * per_page)
    pages = max(1, math.ceil(total / per_page))
    page = max(0, min(page, pages - 1))

    sort_titles = {"act": "По активности", "new": "Новые", "top": "Топ по паролям"}
    title = sort_titles.get(sort_by, "Пользователи")

    table_rows = ["<tr><th>Юзер</th><th>Пароли</th><th>Действия</th><th>Где был</th><th>Когда</th></tr>"]
    plain_lines = [f"{mark('search')} <b>Пользователи · {e(title)}</b> ({page + 1}/{pages})", ""]
    user_btns: list[list[ActionButton]] = []
    pair: list[ActionButton] = []

    for u in rows:
        uid = u["user_id"]
        who = _user_label(uid, u["username"], u["fullname"], rich=True)
        where = e(u["last_screen"] or "—")
        when = fmt_tg_time(u["last_seen_ts"])
        table_rows.append(f"<tr><td>{who}</td><td>{u['passwords_count']}</td><td>{u['total_actions']}</td><td>{where}</td><td>{when}</td></tr>")

        p_who = _user_label(uid, u["username"], u["fullname"], rich=False)
        plain_lines.append(f"• {p_who} (id:{uid}) | 🔑 {u['passwords_count']} | {where}")

        btn_label = f"@{u['username']}" if u["username"] and u["username"] != "None" else f"id:{uid}"
        pair.append(ActionButton(btn_label[:20], f"adm:u:{uid}:0"))
        if len(pair) == 2:
            user_btns.append(pair)
            pair = []
    if pair:
        user_btns.append(pair)

    rich_html = (
        f"<h2>{mark('search', rich=True)} Пользователи · {e(title)}</h2>"
        f"<p>Страница <b>{page + 1}/{pages}</b> · Всего: <b>{total}</b></p>"
        f"<table compact striped>{''.join(table_rows)}</table>"
    )
    fallback_html = "\n".join(plain_lines)

    nav_row: list[ActionButton] = []
    if page > 0:
        nav_row.append(ActionButton("◀️ Назад", f"adm:users:{sort_by}:{page - 1}"))
    nav_row.append(ActionButton("Найти", "adm:find", emoji="search"))
    if page + 1 < pages:
        nav_row.append(ActionButton("Вперёд ▶️", f"adm:users:{sort_by}:{page + 1}"))

    buttons: ButtonRows = [
        [
            ActionButton("Активные", "adm:users:act:0", style="primary" if sort_by == "act" else None),
            ActionButton("Новые", "adm:users:new:0", style="primary" if sort_by == "new" else None),
            ActionButton("Топ", "adm:users:top:0", style="primary" if sort_by == "top" else None),
        ],
        *user_btns,
        nav_row,
        [ActionButton("В дашборд", "adm:home", emoji="report")],
    ]
    return rich_html, fallback_html, buttons


def _render_user_card(user_id: int, page: int = 0) -> tuple[str, str, ButtonRows]:
    db = get_db()
    per_page = 8
    card = db.get_user_card(user_id, events_limit=per_page, events_offset=page * per_page)
    if not card:
        return (
            f"<h2>{mark('error', rich=True)} Пользователь {user_id} не найден</h2>",
            f"{mark('error')} Пользователь <code>{user_id}</code> не найден.",
            [[ActionButton("К списку", "adm:users:act:0"), ActionButton("В дашборд", "adm:home")]],
        )

    u = card["user"]
    events = card["events"]
    total_ev = card["total_events"]
    pages = max(1, math.ceil(total_ev / per_page))

    profile_rows = (
        f"<tr><th>ID</th><td><code>{u['user_id']}</code></td></tr>"
        f"<tr><th>Пользователь</th><td>{_user_label(u['user_id'], u['username'], u['fullname'], rich=True)} ({e(u['fullname'] or '—')})</td></tr>"
        f"<tr><th>Паролей</th><td><b>{u['passwords_count']}</b> · Всего действий: <b>{u['total_actions']}</b></td></tr>"
        f"<tr><th>Где сейчас</th><td>{e(u['last_screen'] or '—')}</td></tr>"
        f"<tr><th>Последний вход</th><td>{fmt_tg_time(u['last_seen_ts'])}</td></tr>"
        f"<tr><th>Первый вход</th><td>{fmt_tg_time(u['first_seen_ts'])} ({e(u['first_login'])})</td></tr>"
    )

    ev_rows = ["<tr><th>Где</th><th>Что</th><th>Когда</th></tr>"]
    plain_ev = []
    for ev in events:
        badge = _status_badge(ev["status"], rich=True)
        ev_rows.append(
            f"<tr><td>{badge} {e(ev['screen'] or '—')}</td>"
            f"<td>{e(ev['summary'] or ev['action'])}</td>"
            f"<td>{fmt_tg_time(ev['created_at'])}</td></tr>"
        )
        plain_ev.append(
            f"• {e(ev['screen'] or '—')} → {e(ev['summary'] or ev['action'])} ({fmt_plain_time(ev['created_at'])})"
        )

    rich_html = (
        f"<h2>{mark('idea', rich=True)} Карточка пользователя</h2>"
        f"<table compact striped>{profile_rows}</table>"
        f"<h3>{mark('time', rich=True)} История действий ({page + 1}/{pages})</h3>"
        + (f"<table compact striped>{''.join(ev_rows)}</table>" if events else "<p>История событий пока пуста.</p>")
    )

    fallback_html = (
        f"<b>Пользователь {u['user_id']}</b> (@{e(u['username'])})\n"
        f"Паролей: <b>{u['passwords_count']}</b> | Действий: <b>{u['total_actions']}</b>\n"
        f"Где был: {e(u['last_screen'] or '—')} | Был: {fmt_plain_time(u['last_seen_ts'])}\n\n"
        f"<b>История:</b>\n" + ("\n".join(plain_ev) if plain_ev else "Пусто.")
    )

    nav_row: list[ActionButton] = []
    if page > 0:
        nav_row.append(ActionButton("◀️ Новее", f"adm:u:{user_id}:{page - 1}"))
    if page + 1 < pages:
        nav_row.append(ActionButton("Раньше ▶️", f"adm:u:{user_id}:{page + 1}"))

    buttons: ButtonRows = [
        [
            ActionButton("Сбросить счётчик", f"adm:a:rst:{user_id}", emoji="edit"),
        ],
    ]
    if nav_row:
        buttons.append(nav_row)
    buttons.append([
        ActionButton("Пользователи", "adm:users:act:0", emoji="search"),
        ActionButton("Дашборд", "adm:home", emoji="report"),
    ])
    return rich_html, fallback_html, buttons


def _render_settings() -> tuple[str, str, ButtonRows]:
    db = get_db()
    s = db.get_admin_settings()
    items = [
        ("notify_error", "Ошибки и сбои"),
        ("notify_new_user", "Новые пользователи"),
    ]
    rows_html = "".join(
        f"<tr><th>{e(label)}</th><td>{'Вкл ✅' if s.get(key) else 'Выкл'}</td></tr>"
        for key, label in items
    )
    rich_html = (
        f"<h2>{mark('notification', rich=True)} Уведомления и журнал</h2>"
        f"<table compact striped>{rows_html}</table>"
        f"<blockquote>При включении тумблера бот отправляет live Rich-алерт всем админам из ADMIN_IDS.</blockquote>"
    )
    fallback_html = (
        f"{mark('notification')} <b>Уведомления OnlyPass</b>\n\n"
        + "\n".join(f"• {lbl}: <b>{'Вкл' if s.get(k) else 'Выкл'}</b>" for k, lbl in items)
    )
    buttons: ButtonRows = [
        [
            ActionButton(
                f"Ошибки: {'Вкл' if s.get('notify_error') else 'Выкл'}",
                "adm:tog:notify_error",
                style="success" if s.get("notify_error") else None,
            ),
        ],
        [
            ActionButton(
                f"Новые юзеры: {'Вкл' if s.get('notify_new_user') else 'Выкл'}",
                "adm:tog:notify_new_user",
                style="success" if s.get("notify_new_user") else None,
            ),
            ActionButton("Сжать старые логи", "adm:cmp", emoji="archive"),
        ],
        [ActionButton("В дашборд", "adm:home", emoji="report")],
    ]
    return rich_html, fallback_html, buttons


async def _send_search_results(message: types.Message, query: str) -> None:
    results = get_db().find_users(query)
    if not results:
        await answer_rich(
            message,
            f"<h2>{mark('search', rich=True)} Никого не найдено</h2><p>Запрос: <code>{e(query)}</code></p>",
            f"Никого не найдено по запросу <code>{e(query)}</code>.",
            buttons=[[ActionButton("Новый поиск", "adm:find", emoji="search"), ActionButton("Дашборд", "adm:home")]],
        )
        return
    if len(results) == 1:
        r_html, f_html, btns = _render_user_card(int(results[0]["user_id"]), 0)
        await answer_rich(message, r_html, f_html, buttons=btns)
        return

    rows = ["<tr><th>Юзер</th><th>Пароли</th><th>Где был</th></tr>"]
    btns: ButtonRows = []
    for u in results:
        uid = u["user_id"]
        rows.append(
            f"<tr><td>{_user_label(uid, u['username'], u['fullname'], rich=True)}</td>"
            f"<td>{u['passwords_count']}</td>"
            f"<td>{e(u['last_screen'] or '—')}</td></tr>"
        )
        lbl = f"@{u['username']}" if u["username"] and u["username"] != "None" else f"id:{uid}"
        btns.append([ActionButton(f"Открыть {lbl}", f"adm:u:{uid}:0")])
    btns.append([ActionButton("Дашборд", "adm:home", emoji="report")])
    await answer_rich(
        message,
        f"<h2>{mark('search', rich=True)} Результаты поиска</h2><table compact striped>{''.join(rows)}</table>",
        f"Найдено пользователей: {len(results)}",
        buttons=btns,
    )


@router_admin.message(IsAdmin(), Command("admin"))
async def cmd_admin(message: types.Message, state: FSMContext) -> None:
    await state.clear()
    r_html, f_html, btns = _render_dashboard()
    await answer_rich(message, r_html, f_html, buttons=btns)


@router_admin.message(IsAdmin(), Command("admin_find"))
async def cmd_admin_find(message: types.Message, state: FSMContext) -> None:
    await state.clear()
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await state.set_state(AdminFindState.query)
        await answer_rich(
            message,
            f"<h2>{mark('search', rich=True)} Поиск пользователя</h2><p>Отправьте <code>user_id</code>, <code>@username</code> или имя.</p>",
            "Отправьте <code>user_id</code>, <code>@username</code> или имя.",
            buttons=[[ActionButton("Отмена", "adm:home")]],
        )
        return
    await _send_search_results(message, parts[1].strip())


@router_admin.message(IsAdmin(), AdminFindState.query)
async def handle_admin_find_input(message: types.Message, state: FSMContext) -> None:
    await state.clear()
    await _send_search_results(message, (message.text or "").strip())


@router_admin.callback_query(F.data.startswith("adm:"))
async def cb_admin(callback: types.CallbackQuery, state: FSMContext) -> None:
    if not callback.from_user or callback.from_user.id not in load_settings().admin_ids:
        await callback.answer("Нет доступа", show_alert=True)
        return
    if callback.message is None:
        await callback.answer()
        return

    parts = (callback.data or "").split(":")
    action = parts[1] if len(parts) > 1 else "home"
    if action != "find":
        await state.clear()

    if action == "home":
        r_html, f_html, btns = _render_dashboard()
        await edit_rich(callback.message, r_html, f_html, buttons=btns)
    elif action == "feed":
        f_kind = parts[2] if len(parts) > 2 else "all"
        page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
        r_html, f_html, btns = _render_feed(f_kind, page)
        await edit_rich(callback.message, r_html, f_html, buttons=btns)
    elif action == "users":
        sort_by = parts[2] if len(parts) > 2 else "act"
        page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
        r_html, f_html, btns = _render_users(sort_by, page)
        await edit_rich(callback.message, r_html, f_html, buttons=btns)
    elif action == "find":
        await state.set_state(AdminFindState.query)
        await edit_rich(
            callback.message,
            f"<h2>{mark('search', rich=True)} Поиск пользователя</h2><p>Отправьте <code>user_id</code>, <code>@username</code> или имя следующим сообщением.</p>",
            "Отправьте <code>user_id</code>, <code>@username</code> или имя.",
            buttons=[[ActionButton("Отмена", "adm:home")]],
        )
    elif action == "u" and len(parts) >= 3:
        uid = int(parts[2])
        page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
        r_html, f_html, btns = _render_user_card(uid, page)
        await edit_rich(callback.message, r_html, f_html, buttons=btns)
    elif action == "a" and len(parts) >= 4:
        sub, uid = parts[2], int(parts[3])
        db = get_db()
        if sub == "rst":
            db.reset_passwords_count(uid)
            await callback.answer("Счётчик паролей обнулён")
        r_html, f_html, btns = _render_user_card(uid, 0)
        await edit_rich(callback.message, r_html, f_html, buttons=btns)
        return
    elif action == "set":
        r_html, f_html, btns = _render_settings()
        await edit_rich(callback.message, r_html, f_html, buttons=btns)
    elif action == "tog" and len(parts) >= 3:
        state_on = get_db().toggle_admin_setting(parts[2])
        await callback.answer("Включено" if state_on else "Выключено")
        r_html, f_html, btns = _render_settings()
        await edit_rich(callback.message, r_html, f_html, buttons=btns)
        return
    elif action == "cmp":
        removed = get_db().compact_events()
        await callback.answer(f"Удалено записей: {removed}", show_alert=True)
        r_html, f_html, btns = _render_settings()
        await edit_rich(callback.message, r_html, f_html, buttons=btns)
        return

    await callback.answer()
