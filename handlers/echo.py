from __future__ import annotations

from aiogram import F, Router, types


echo_router = Router()


@echo_router.message(F.text)
async def echo_text(message: types.Message) -> None:
    if message.chat.type == "private":
        await message.answer(
            "Прости, я не понял тебя...\n\nНажми /start чтобы перезапустить бота! 😉"
        )


@echo_router.message(F.sticker)
async def echo_sticker(message: types.Message) -> None:
    if message.chat.type == "private":
        await message.answer(
            "Крутой стикер! Но я не совсем понял его значение...\n\nНажми /start чтобы перезапустить бота! 😉"
        )


@echo_router.message(F.photo)
async def echo_image(message: types.Message) -> None:
    if message.chat.type == "private":
        await message.answer(
            "Я вижу, ты прислал фото...Но я не могу распознать что на нем...\n\nНажми /start чтобы перезапустить бота! 😉"
        )


@echo_router.message(F.voice)
async def echo_voice(message: types.Message) -> None:
    if message.chat.type == "private":
        await message.answer(
            "У тебя такой крутой голос! Но я еще не умею распознавать голосовые сообщения...\n\nНажми /start чтобы перезапустить бота! 😉"
        )
