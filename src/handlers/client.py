from __future__ import annotations

import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from src.assistant import RagAssistantService
from src.database import BotRepository
from src.keyboards import answer_actions_kb, cancel_kb, start_kb
from src.llm import LLMError
from src.states import ManagerRequestForm

logger = logging.getLogger(__name__)
router = Router(name="client")

_QUICK_PROMPTS: dict[str, str] = {
    "quick:pricing": "Какие тарифы на упаковку, маркировку и хранение?",
    "quick:timing": "Какие сроки обработки партий и условия доставки?",
}


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    repo: BotRepository,
    company_name: str,
    admin_ids: frozenset[int],
) -> None:
    await state.clear()
    if message.from_user:
        await repo.upsert_user(
            message.from_user.id,
            message.from_user.username,
            message.from_user.full_name,
        )
    is_admin = message.from_user is not None and message.from_user.id in admin_ids
    await message.answer(
        f"👋 Привет! Я ИИ-консультант <b>{escape(company_name)}</b>.\n\n"
        "Задай любой вопрос по прайсу, условиям работы, срокам или доставке — "
        "я найду точный ответ в базе знаний компании за пару секунд.\n\n"
        "Можешь просто написать вопрос в чат или выбрать пример ниже:",
        reply_markup=start_kb(is_admin=is_admin),
    )


@router.message(Command("reset"))
async def cmd_reset(message: Message, state: FSMContext, repo: BotRepository) -> None:
    await state.clear()
    if message.from_user:
        await repo.clear_history(message.from_user.id)
    await message.answer("🔄 Контекст диалога очищен. Задавай новый вопрос!")


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Действие отменено. Можешь просто написать свой вопрос в чат.")


@router.callback_query(F.data == "chat:reset")
async def cb_reset(callback: CallbackQuery, state: FSMContext, repo: BotRepository) -> None:
    await state.clear()
    await repo.clear_history(callback.from_user.id)
    await callback.answer("Диалог сброшен")
    if callback.message:
        await callback.message.answer("🔄 Контекст диалога очищен. Задавай новый вопрос!")


@router.callback_query(F.data == "form:cancel")
async def cb_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer("Отменено")
    if callback.message:
        await callback.message.answer("Отменено. Можешь задать любой вопрос ИИ-консультанту.")


@router.callback_query(F.data == "lead:start")
async def cb_manager_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ManagerRequestForm.entering_contact)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "📞 <b>Связь с менеджером</b>\n\n"
            "Напиши свой номер телефона или удобный контакт для связи:",
            reply_markup=cancel_kb(),
        )


@router.message(ManagerRequestForm.entering_contact, F.text)
async def msg_manager_contact(message: Message, state: FSMContext) -> None:
    contact = (message.text or "").strip()
    if len(contact) < 5:
        await message.answer("⚠️ Укажи корректный телефон или контакт (минимум 5 символов).")
        return
    await state.update_data(contact=contact)
    await state.set_state(ManagerRequestForm.entering_question)
    await message.answer(
        "Кратко опиши задачу или партию (что нужно рассчитать/уточнить):",
        reply_markup=cancel_kb(),
    )


@router.message(ManagerRequestForm.entering_question, F.text)
async def msg_manager_question(
    message: Message,
    state: FSMContext,
    bot: Bot,
    repo: BotRepository,
    admin_ids: frozenset[int],
) -> None:
    data = await state.get_data()
    contact = data["contact"]
    question = (message.text or "").strip()[:1000]
    user = message.from_user
    assert user is not None

    req_id = await repo.create_manager_request(
        user_id=user.id,
        username=user.username,
        contact=contact,
        question=question,
    )
    await state.clear()

    await message.answer(
        f"✅ <b>Заявка #{req_id} передана менеджеру!</b>\n"
        "Специалист свяжется с тобой в ближайшее рабочее время."
    )

    tg_ref = f"@{escape(user.username)}" if user.username else f"ID: <code>{user.id}</code>"
    admin_text = (
        f"🔔 <b>Запрос менеджера #{req_id} (из ИИ-бота)</b>\n\n"
        f"👤 <b>Клиент:</b> {escape(user.full_name)} ({tg_ref})\n"
        f"📞 <b>Контакт:</b> <code>{escape(contact)}</code>\n"
        f"💬 <b>Запрос:</b> {escape(question)}"
    )
    for admin_id in admin_ids:
        try:
            await bot.send_message(chat_id=admin_id, text=admin_text)
        except TelegramAPIError as exc:
            logger.warning("Не удалось уведомить админа %s: %s", admin_id, exc)


@router.callback_query(F.data.in_(_QUICK_PROMPTS))
async def cb_quick_question(
    callback: CallbackQuery,
    bot: Bot,
    assistant: RagAssistantService,
    repo: BotRepository,
) -> None:
    question = _QUICK_PROMPTS[callback.data or ""]
    await callback.answer("Ищу в базе знаний...")
    if callback.message:
        await _answer_user_question(
            message=callback.message,
            user_id=callback.from_user.id,
            username=callback.from_user.username,
            full_name=callback.from_user.full_name,
            question=question,
            bot=bot,
            assistant=assistant,
            repo=repo,
        )


@router.message(F.text & ~F.text.startswith("/"))
async def msg_free_question(
    message: Message,
    bot: Bot,
    assistant: RagAssistantService,
    repo: BotRepository,
) -> None:
    if not message.from_user or not message.text:
        return
    await _answer_user_question(
        message=message,
        user_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
        question=message.text.strip(),
        bot=bot,
        assistant=assistant,
        repo=repo,
    )


async def _answer_user_question(
    *,
    message: Message,
    user_id: int,
    username: str | None,
    full_name: str,
    question: str,
    bot: Bot,
    assistant: RagAssistantService,
    repo: BotRepository,
) -> None:
    await repo.upsert_user(user_id, username, full_name)
    await bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)

    try:
        reply = await assistant.answer(user_id=user_id, question=question)
    except LLMError as exc:
        logger.error("LLM error: %s", exc)
        await message.answer(
            "⚠️ Не удалось получить ответ от ИИ-модели прямо сейчас. "
            "Попробуй ещё раз через минуту или позови менеджера.",
            reply_markup=answer_actions_kb(),
        )
        return

    text = escape(reply.answer)
    if reply.sources:
        sources_str = ", ".join(escape(s) for s in reply.sources)
        text += f"\n\n<i>📚 Источники: {sources_str}</i>"

    await message.answer(text, reply_markup=answer_actions_kb())
