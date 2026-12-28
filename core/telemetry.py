"""Middleware и хелперы телеметрии (Кто / Где / Что / Когда) и live-уведомлений."""

from __future__ import annotations

import logging
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update, User

from onlypass.config import load_settings
from onlypass.core.emojis import mark
from onlypass.core.rich import e, fmt_plain_time, fmt_tg_time, send_rich
from onlypass.database.database import get_db

logger = logging.getLogger(__name__)

_SCREEN_LABELS = {
    "menu_OnlyPass": ("Главное меню", "screen_view", "Открыто главное меню"),
    "create_code_OnlyPass": ("Конструктор кода", "create_config", "Открыт конструктор кода"),
    "random_config_code": ("Конструктор кода", "screen_view", "Случайный код конфигурации"),
    "password_OnlyPass": ("Генерация пароля", "screen_view", "Начата генерация пароля"),
    "profile_OnlyPass": ("Профиль", "screen_view", "Открыт профиль"),
    "start_1_OnlyPass": ("Онбординг", "screen_view", "Шаг 1: Как это работает"),
    "start_2_OnlyPass": ("Онбординг", "screen_view", "Шаг 2: Создание кода"),
}


def _resolve_callback_screen(data: str | None) -> tuple[str, str, str] | None:
    if not data:
        return None
    if data in _SCREEN_LABELS:
        return _SCREEN_LABELS[data]
    if "|" in data:
        return ("Конструктор кода", "screen_view", "Настройка параметров шифра")
    return None


async def maybe_notify_admins(
    bot: Any,
    kind: str,
    title: str,
    rows: list[tuple[str, str]],
    *,
    details: str | None = None,
) -> None:
    """Отправляет Rich-уведомление админам, если включён соответствующий тумблер."""
    if bot is None:
        return
    try:
        db = get_db()
        settings_map = db.get_admin_settings()
        setting_key = {
            "new_user": "notify_new_user",
            "payment": "notify_payment",
            "error": "notify_error",
        }.get(kind)
        if setting_key and not settings_map.get(setting_key, False):
            return

        emoji_key = {"new_user": "add", "payment": "money", "error": "error"}.get(kind, "notification")
        table_rows = "".join(f"<tr><th>{e(k)}</th><td>{v}</td></tr>" for k, v in rows)
        det_html = f"<details><summary>Детали</summary><p><code>{e(details)}</code></p></details>" if details else ""
        rich_html = f"<h3>{mark(emoji_key, rich=True)} OnlyPass · {e(title)}</h3><table compact striped>{table_rows}</table>{det_html}"

        plain_lines = [f"{mark(emoji_key)} <b>OnlyPass · {e(title)}</b>", ""]
        for k, v in rows:
            plain_lines.append(f"<b>{e(k)}:</b> {v}")
        if details:
            plain_lines.append(f"\n<code>{e(details)}</code>")
        fallback_html = "\n".join(plain_lines)

        for admin_id in load_settings().admin_ids:
            try:
                await send_rich(bot, admin_id, rich_html, fallback_html)
            except Exception as err:
                logger.warning("Не удалось отправить live-алерт админу %s: %s", admin_id, err)
    except Exception as err:
        logger.warning("Ошибка maybe_notify_admins: %s", err)


async def track_event(
    *,
    bot: Any = None,
    user: User | None,
    chat_type: str = "private",
    screen: str,
    action: str,
    status: str = "ok",
    summary: str = "",
    meta: dict[str, Any] | None = None,
    notify_kind: str | None = None,
) -> None:
    if user is None:
        return
    try:
        db = get_db()
        db.log_event(
            user_id=user.id,
            username=user.username,
            fullname=user.full_name,
            chat_type=chat_type,
            screen=screen,
            action=action,
            status=status,
            summary=summary,
            meta=meta,
        )
        if notify_kind and bot is not None:
            now_ts = int(time.time())
            uname = f"@{user.username}" if user.username else f"id:{user.id}"
            await maybe_notify_admins(
                bot,
                notify_kind,
                summary or action,
                [
                    ("Кто", f'<a href="tg://user?id={user.id}">{e(user.full_name or uname)}</a> ({e(uname)})'),
                    ("Где", e(screen)),
                    ("Когда", fmt_tg_time(now_ts)),
                ],
                details=(meta or {}).get("error") if status == "error" else None,
            )
    except Exception as err:
        logger.warning("Ошибка телеметрии track_event: %s", err)


class TelemetryMiddleware(BaseMiddleware):
    """Фиксирует активность пользователя, переходы по экранам и перехватывает ошибки."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user: User | None = None
        chat_type = "private"
        screen: str | None = None
        auto_action: tuple[str, str, str] | None = None
        skip_tracking = False

        target_msg: Message | None = None
        target_cb: CallbackQuery | None = None

        if isinstance(event, Update):
            if event.message:
                target_msg = event.message
            elif event.callback_query:
                target_cb = event.callback_query
        elif isinstance(event, Message):
            target_msg = event
        elif isinstance(event, CallbackQuery):
            target_cb = event

        if target_msg:
            user = target_msg.from_user
            chat_type = target_msg.chat.type if target_msg.chat else "private"
            text = (target_msg.text or "").strip()
            if text.startswith("/admin"):
                skip_tracking = True
            elif text.startswith("/start"):
                screen = "Старт / Меню"
                auto_action = (screen, "start", "Команда /start")
        elif target_cb:
            user = target_cb.from_user
            chat_type = target_cb.message.chat.type if target_cb.message and target_cb.message.chat else "private"
            cb_data = target_cb.data or ""
            if cb_data.startswith("adm:"):
                skip_tracking = True
            else:
                resolved = _resolve_callback_screen(cb_data)
                if resolved:
                    screen = resolved[0]
                    auto_action = resolved

        bot = data.get("bot")
        if user and not skip_tracking:
            try:
                db = get_db()
                is_new = db.touch_user(user.id, user.username, user.full_name, screen=screen)
                if is_new:
                    uname = f"@{user.username}" if user.username else f"id:{user.id}"
                    db.log_event(
                        user_id=user.id,
                        username=user.username,
                        fullname=user.full_name,
                        chat_type=chat_type,
                        screen=screen or "Старт",
                        action="user_joined",
                        status="ok",
                        summary="Новый пользователь",
                    )
                    await maybe_notify_admins(
                        bot,
                        "new_user",
                        "Новый пользователь",
                        [
                            ("Кто", f'<a href="tg://user?id={user.id}">{e(user.full_name or uname)}</a> ({e(uname)})'),
                            ("Когда", fmt_tg_time(int(time.time()))),
                        ],
                    )
                if auto_action:
                    db.log_event(
                        user_id=user.id,
                        username=user.username,
                        fullname=user.full_name,
                        chat_type=chat_type,
                        screen=auto_action[0],
                        action=auto_action[1],
                        status="ok",
                        summary=auto_action[2],
                    )
            except Exception as err:
                logger.warning("Ошибка TelemetryMiddleware pre-hook: %s", err)

        try:
            return await handler(event, data)
        except Exception as exc:
            if user and not skip_tracking:
                await track_event(
                    bot=bot,
                    user=user,
                    chat_type=chat_type,
                    screen=screen or "Неизвестный экран",
                    action="error",
                    status="error",
                    summary=f"Сбой: {type(exc).__name__}",
                    meta={"error": str(exc)[:400]},
                    notify_kind="error",
                )
            raise
