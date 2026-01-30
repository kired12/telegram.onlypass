from __future__ import annotations

import random

from aiogram import Router, types
from aiogram.fsm.context import FSMContext

from handlers.keyboard import add_menu


router_password = Router()

# Индексы по умолчанию для каждой строки (1 строка с 4 кнопками и 8 строк по 7 кнопок)
DEFAULT_INDICES = [0] + [3] * 8

# Кнопки для клавиатуры
BUTTONS = [
    ["Ничего", "С заглавной", "Добавить❗️", "Оба варианта"],
    ["-3", "-2", "-1", "A", "+1", "+2", "+3"],
    ["-3", "-2", "-1", "A", "+1", "+2", "+3"],
    ["-3", "-2", "-1", "A", "+1", "+2", "+3"],
    ["-3", "-2", "-1", "A", "+1", "+2", "+3"],
    ["-3", "-2", "-1", "A", "+1", "+2", "+3"],
    ["-3", "-2", "-1", "A", "+1", "+2", "+3"],
    ["-3", "-2", "-1", "A", "+1", "+2", "+3"],
    ["-3", "-2", "-1", "A", "+1", "+2", "+3"],
]

STATE_KEY = "config_indices"


def get_code_mapping(selected_btn: str) -> str:
    code_mapping = {
        "Ничего": "0",
        "С заглавной": "1",
        "Добавить❗️": "2",
        "Оба варианта": "3",
        "A": "0",
        "+1": "1",
        "+2": "2",
        "+3": "3",
        "-1": "4",
        "-2": "5",
        "-3": "6",
    }
    return code_mapping.get(selected_btn, "")


def generate_inline_keyboard(indices: list[int]) -> types.InlineKeyboardMarkup:
    inline_keyboard = []

    for row_index, button_row in enumerate(BUTTONS):
        if row_index >= len(indices):
            break

        row = [
            types.InlineKeyboardButton(
                text=f"{label} {'✅' if button_index == indices[row_index] else ''}".strip(),
                callback_data=f"{row_index}|{button_index}",
            )
            for button_index, label in enumerate(button_row)
        ]
        inline_keyboard.append(row)

    inline_keyboard.append(
        [types.InlineKeyboardButton(text="Случайный код 🎲", callback_data="random_config_code")]
    )

    return types.InlineKeyboardMarkup(inline_keyboard=inline_keyboard)


async def _get_indices(state: FSMContext) -> list[int]:
    data = await state.get_data()
    indices = data.get(STATE_KEY)
    if isinstance(indices, list) and all(isinstance(i, int) for i in indices):
        return indices
    return DEFAULT_INDICES[:]


async def _set_indices(state: FSMContext, indices: list[int]) -> None:
    await state.update_data({STATE_KEY: indices})


async def _render(call: types.CallbackQuery, state: FSMContext) -> None:
    indices = await _get_indices(state)
    keyboard = generate_inline_keyboard(indices)
    keyboard = await add_menu(keyboard)

    selected_buttons = [BUTTONS[i][indices[i]] for i in range(len(BUTTONS))]
    config_code = "".join(map(get_code_mapping, selected_buttons))

    text = (
        f"Придумайте код конфигурации, ваш текущий код: <code>{config_code}</code> 🔑\n\n"
        "<b>⚠️ Обязательно сохраните код в безопасном месте, чтобы не потерять доступ к своим паролям!</b>"
    )

    await call.message.edit_text(text=text, parse_mode="html", reply_markup=keyboard)


@router_password.callback_query(lambda c: c.data == "create_code_OnlyPass")
async def configure(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() is not None:
        return

    await _set_indices(state, DEFAULT_INDICES[:])
    await _render(callback_query, state)


@router_password.callback_query(lambda c: c.data and "|" in c.data)
async def handle_button(call: types.CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() is not None:
        return

    row_index, button_index = map(int, call.data.split("|", 1))

    indices = await _get_indices(state)
    # Следим, чтобы длина совпадала с числом строк.
    while len(indices) < len(BUTTONS):
        indices.append(0)

    indices[row_index] = 0 if indices[row_index] == button_index else button_index
    await _set_indices(state, indices)

    await _render(call, state)


@router_password.callback_query(lambda c: c.data == "random_config_code")
async def randomize_buttons(call: types.CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() is not None:
        return

    random_indices = [random.randint(0, len(BUTTONS[row_index]) - 1) for row_index in range(len(BUTTONS))]
    await _set_indices(state, random_indices)

    await _render(call, state)
