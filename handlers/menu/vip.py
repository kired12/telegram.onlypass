from __future__ import annotations

from aiogram import F, Router, types
from aiogram.types import LabeledPrice, Message, PreCheckoutQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext

from database.database import op_db_change


router_menu = Router()


def payment_keyboard() -> types.InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Оплатить 50 ⭐️", pay=True)
    return builder.as_markup()


@router_menu.callback_query(lambda c: c.data == "vip_OnlyPass")
async def send_invoice_handler(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    # Платежи Stars не используют provider token; для aiogram он должен быть пустой строкой.
    await callback_query.answer(
        "Перед покупкой ознакомьтесь с Условиями пользования в разделе FAQ!",
        show_alert=True,
    )

    user_id = callback_query.from_user.id

    prices = [LabeledPrice(label="VIP-доступ", amount=50)]

    await callback_query.bot.send_invoice(
        chat_id=user_id,
        title="Подключить VIP",
        description="Безграничная генерация паролей 🌌",
        payload=f"vip:{user_id}",
        provider_token="",
        currency="XTR",
        prices=prices,
        reply_markup=payment_keyboard(),
    )


@router_menu.pre_checkout_query()
async def on_pre_checkout_query(pre_checkout_query: PreCheckoutQuery) -> None:
    # Подтверждаем готовность принять платеж.
    await pre_checkout_query.answer(ok=True)


@router_menu.message(F.successful_payment)
async def successful_payment_handler(message: Message) -> None:
    # Успешная оплата Stars.
    user_id = message.from_user.id
    op_db_change(user_id, "VIP", "true")

    await message.answer(
        "Поздравляем и спасибо за поддержку! Теперь вы можете безгранично пользоваться ботом 😌"
    )
