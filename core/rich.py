"""Транспорт и хелперы Telegram Rich Messages с fallback на стандартный HTML."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from html import escape
from typing import Any, ClassVar, Literal
from zoneinfo import ZoneInfo

from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import TelegramMethod
from aiogram.types import CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup, Message

from onlypass.core.emojis import EMOJI

ButtonStyle = Literal["danger", "success", "primary"]
MSK_TZ = ZoneInfo("Europe/Moscow")


@dataclass(frozen=True)
class ActionButton:
    text: str
    callback_data: str | None = None
    emoji: str | None = None
    style: ButtonStyle | None = None
    url: str | None = None
    switch_inline_query: str | None = None
    copy_text: str | None = None


ButtonRows = list[list[ActionButton]]


class SendRichMessage(TelegramMethod[Message]):
    __returning__: ClassVar[type[Message]] = Message
    __api_method__: ClassVar[str] = "sendRichMessage"

    chat_id: int | str
    rich_message: dict[str, Any]
    reply_markup: InlineKeyboardMarkup | None = None
    disable_notification: bool | None = None


class EditRichMessage(TelegramMethod[Message | bool]):
    __returning__: ClassVar[Any] = Message
    __api_method__: ClassVar[str] = "editMessageText"

    chat_id: int | str
    message_id: int
    rich_message: dict[str, Any]
    reply_markup: InlineKeyboardMarkup | None = None


def e(value: Any) -> str:
    text = "—" if value is None or value == "" else str(value)
    return escape(text, quote=True).replace("&#x27;", "&#39;")


def fmt_tg_time(unix_ts: int | float | None, *, fmt: str = "wDT") -> str:
    if not unix_ts:
        return "—"
    ts = int(unix_ts)
    if ts <= 0:
        return "—"
    dt = datetime.fromtimestamp(ts, tz=MSK_TZ).strftime("%d.%m.%y %H:%M")
    return f'<tg-time unix="{ts}" format="{fmt}">{dt}</tg-time>'


def fmt_plain_time(unix_ts: int | float | None) -> str:
    if not unix_ts:
        return "—"
    ts = int(unix_ts)
    if ts <= 0:
        return "—"
    return datetime.fromtimestamp(ts, tz=MSK_TZ).strftime("%d.%m.%y %H:%M")


def inline_keyboard(rows: ButtonRows) -> InlineKeyboardMarkup | None:
    if not rows:
        return None
    keyboard = []
    for row in rows:
        if not row:
            continue
        kb_row = []
        for button in row:
            kb_row.append(
                InlineKeyboardButton(
                    text=button.text,
                    callback_data=button.callback_data,
                    url=button.url,
                    switch_inline_query=button.switch_inline_query,
                    copy_text=CopyTextButton(text=button.copy_text) if button.copy_text else None,
                    icon_custom_emoji_id=EMOJI[button.emoji].custom_id if button.emoji else None,
                    style=button.style,
                )
            )
        keyboard.append(kb_row)
    return InlineKeyboardMarkup(inline_keyboard=keyboard) if keyboard else None


def rich_buttons(rows: ButtonRows) -> str:
    rendered = []
    for row in rows:
        if not row:
            continue
        buttons = []
        for button in row:
            style = f' style="{button.style}"' if button.style else ""
            prefix = EMOJI[button.emoji].html + " " if button.emoji else ""
            if button.url:
                attr = f'type="url" url="{e(button.url)}"'
            elif button.switch_inline_query is not None:
                attr = f'type="switch_inline_query" query="{e(button.switch_inline_query)}"'
            elif button.copy_text is not None:
                attr = f'type="copy_text" text="{e(button.copy_text)}"'
            else:
                attr = f'type="callback_data" data="{e(button.callback_data)}"'
            buttons.append(f"<tg-button {attr}{style}>{prefix}{e(button.text)}</tg-button>")
        rendered.append('<tg-button-row align="center">' + "".join(buttons) + "</tg-button-row>")
    return "".join(rendered)


def _is_not_modified(error: TelegramBadRequest) -> bool:
    return "message is not modified" in str(error).lower()


def _fallback_allowed(error: TelegramBadRequest) -> bool:
    text = str(error).lower()
    return any(
        part in text
        for part in ("sendrichmessage", "rich_message", "method not found", "unsupported", "custom emoji", "bad request")
    )


def _plain_markup(markup: InlineKeyboardMarkup | None) -> InlineKeyboardMarkup | None:
    if not isinstance(markup, InlineKeyboardMarkup):
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=b.text,
                    callback_data=b.callback_data,
                    url=b.url,
                    switch_inline_query=b.switch_inline_query,
                    copy_text=b.copy_text,
                )
                for b in row
            ]
            for row in markup.inline_keyboard
        ]
    )


async def send_rich(
    bot: Any,
    chat_id: int | str,
    rich_html: str,
    fallback_html: str,
    *,
    buttons: ButtonRows | None = None,
    reply_markup: InlineKeyboardMarkup | None = None,
    disable_notification: bool | None = None,
) -> Message:
    rows = buttons or []
    html_payload = rich_html + (rich_buttons(rows) if rows and reply_markup is None else "")
    try:
        return await bot(
            SendRichMessage(
                chat_id=chat_id,
                rich_message={"html": html_payload},
                reply_markup=reply_markup,
                disable_notification=disable_notification,
            )
        )
    except TelegramBadRequest as error:
        if not _fallback_allowed(error):
            raise
        markup = reply_markup or inline_keyboard(rows)
        if "custom emoji" in str(error).lower():
            markup = _plain_markup(markup)
        return await bot.send_message(
            chat_id,
            fallback_html,
            parse_mode="HTML",
            reply_markup=markup,
            disable_notification=disable_notification,
            disable_web_page_preview=True,
        )


async def answer_rich(
    message: Message,
    rich_html: str,
    fallback_html: str,
    *,
    buttons: ButtonRows | None = None,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message:
    return await send_rich(
        message.bot,
        message.chat.id,
        rich_html,
        fallback_html,
        buttons=buttons,
        reply_markup=reply_markup,
    )


async def edit_rich(
    message: Message,
    rich_html: str,
    fallback_html: str,
    *,
    buttons: ButtonRows | None = None,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message | bool:
    rows = buttons or []
    html_payload = rich_html + (rich_buttons(rows) if rows and reply_markup is None else "")
    try:
        return await message.bot(
            EditRichMessage(
                chat_id=message.chat.id,
                message_id=message.message_id,
                rich_message={"html": html_payload},
                reply_markup=reply_markup,
            )
        )
    except TelegramBadRequest as error:
        if _is_not_modified(error):
            return False
        if not _fallback_allowed(error):
            raise
        markup = reply_markup or inline_keyboard(rows)
        if "custom emoji" in str(error).lower():
            markup = _plain_markup(markup)
        try:
            return await message.edit_text(
                fallback_html,
                parse_mode="HTML",
                reply_markup=markup,
                disable_web_page_preview=True,
            )
        except TelegramBadRequest as fallback_err:
            if _is_not_modified(fallback_err):
                return False
            raise
