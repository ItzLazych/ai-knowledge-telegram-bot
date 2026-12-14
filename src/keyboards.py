from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def start_kb(*, is_admin: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="💰 Сколько стоит упаковка?", callback_data="quick:pricing"),
        InlineKeyboardButton(text="⏱ Какие сроки?", callback_data="quick:timing"),
    )
    builder.row(
        InlineKeyboardButton(text="📞 Позвать менеджера", callback_data="lead:start"),
        InlineKeyboardButton(text="🔄 Новый диалог", callback_data="chat:reset"),
    )
    if is_admin:
        builder.row(InlineKeyboardButton(text="🔐 Админ-панель", callback_data="admin:home"))
    return builder.as_markup()


def answer_actions_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📞 Позвать менеджера", callback_data="lead:start"),
                InlineKeyboardButton(text="🔄 Новый диалог", callback_data="chat:reset"),
            ]
        ]
    )


def cancel_kb(callback_data: str = "form:cancel") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data=callback_data)]]
    )


def admin_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📚 Документы в базе", callback_data="admin:docs"),
        InlineKeyboardButton(text="📤 Загрузить документ", callback_data="admin:upload"),
    )
    builder.row(
        InlineKeyboardButton(text="🔄 Переиндексировать", callback_data="admin:reindex"),
        InlineKeyboardButton(text="📊 Статистика", callback_data="admin:stats"),
    )
    return builder.as_markup()
