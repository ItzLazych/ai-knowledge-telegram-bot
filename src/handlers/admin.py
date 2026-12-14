from __future__ import annotations

import re
from html import escape
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from src.database import BotRepository
from src.filters import AdminFilter
from src.keyboards import admin_menu_kb, cancel_kb
from src.knowledge_base import SUPPORTED_EXTENSIONS, KnowledgeBase
from src.states import UploadDocForm

router = Router(name="admin")
router.message.filter(AdminFilter())
router.callback_query.filter(AdminFilter())

_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9а-яА-ЯёЁ._-]+")


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext, kb: KnowledgeBase, repo: BotRepository) -> None:
    await state.clear()
    stats = await repo.get_stats()
    await message.answer(
        "<b>🔐 Админ-панель ИИ-бота</b>\n\n"
        f"📚 Документов в базе: <b>{len(kb.document_names)}</b> (чанков: <b>{kb.chunks_count}</b>)\n"
        f"👥 Пользователей: <b>{stats.total_users}</b> · 💬 Вопросов: <b>{stats.total_questions}</b> · "
        f"📞 Заявок менеджеру: <b>{stats.total_manager_requests}</b>",
        reply_markup=admin_menu_kb(),
    )


@router.callback_query(F.data == "admin:home")
async def cb_admin_home(callback: CallbackQuery, state: FSMContext, kb: KnowledgeBase, repo: BotRepository) -> None:
    await state.clear()
    stats = await repo.get_stats()
    if callback.message:
        await callback.message.answer(
            "<b>🔐 Админ-панель ИИ-бота</b>\n\n"
            f"📚 Документов в базе: <b>{len(kb.document_names)}</b> (чанков: <b>{kb.chunks_count}</b>)\n"
            f"👥 Пользователей: <b>{stats.total_users}</b> · 💬 Вопросов: <b>{stats.total_questions}</b> · "
            f"📞 Заявок менеджеру: <b>{stats.total_manager_requests}</b>",
            reply_markup=admin_menu_kb(),
        )
    await callback.answer()


@router.callback_query(F.data == "admin:docs")
async def cb_admin_docs(callback: CallbackQuery, kb: KnowledgeBase) -> None:
    if not kb.document_names:
        text = "📚 База знаний пока пуста. Загрузи файлы <code>.md</code>, <code>.txt</code> или <code>.pdf</code>."
    else:
        items = "\n".join(f"• <code>{escape(name)}</code>" for name in kb.document_names)
        text = f"<b>📚 Загруженные документы ({len(kb.document_names)}):</b>\n\n{items}\n\nВсего фрагментов: <b>{kb.chunks_count}</b>"
    if callback.message:
        await callback.message.answer(text, reply_markup=admin_menu_kb())
    await callback.answer()


@router.callback_query(F.data == "admin:reindex")
async def cb_admin_reindex(callback: CallbackQuery, kb: KnowledgeBase) -> None:
    docs_cnt, chunks_cnt = kb.reload()
    await callback.answer(f"Обновлено: {docs_cnt} док., {chunks_cnt} чанков")
    if callback.message:
        await callback.message.answer(
            f"🔄 База знаний переиндексирована: <b>{docs_cnt}</b> документов, <b>{chunks_cnt}</b> фрагментов.",
            reply_markup=admin_menu_kb(),
        )


@router.callback_query(F.data == "admin:stats")
async def cb_admin_stats(callback: CallbackQuery, kb: KnowledgeBase, repo: BotRepository) -> None:
    stats = await repo.get_stats()
    if callback.message:
        await callback.message.answer(
            "<b>📊 Статистика ИИ-консультанта</b>\n\n"
            f"👥 Пользователей: <b>{stats.total_users}</b>\n"
            f"💬 Вопросов задано: <b>{stats.total_questions}</b>\n"
            f"📞 Передано менеджеру: <b>{stats.total_manager_requests}</b>\n"
            f"📚 Документов / чанков: <b>{len(kb.document_names)} / {kb.chunks_count}</b>",
            reply_markup=admin_menu_kb(),
        )
    await callback.answer()


@router.callback_query(F.data == "admin:upload")
async def cb_admin_upload_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(UploadDocForm.waiting_file)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "📤 Отправь файл базы знаний (<code>.pdf</code>, <code>.md</code> или <code>.txt</code>) прямо сюда.\n"
            "Бот сохранит документ и сразу переиндексирует базу без перезапуска.",
            reply_markup=cancel_kb(),
        )


@router.message(UploadDocForm.waiting_file, F.document)
async def msg_admin_upload_doc(
    message: Message,
    state: FSMContext,
    bot: Bot,
    kb: KnowledgeBase,
) -> None:
    doc = message.document
    assert doc is not None
    orig_name = doc.file_name or "document.txt"
    suffix = Path(orig_name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        await message.answer("⚠️ Поддерживаются только файлы <code>.pdf</code>, <code>.md</code> и <code>.txt</code>.")
        return

    safe_name = _SAFE_FILENAME_RE.sub("_", Path(orig_name).name)
    target_path = kb.knowledge_dir / safe_name
    kb.knowledge_dir.mkdir(parents=True, exist_ok=True)

    await bot.download(doc, destination=target_path)
    docs_cnt, chunks_cnt = kb.reload()
    await state.clear()

    await message.answer(
        f"✅ Файл <code>{escape(safe_name)}</code> загружен!\n"
        f"База знаний обновлена: <b>{docs_cnt}</b> документов, <b>{chunks_cnt}</b> фрагментов.",
        reply_markup=admin_menu_kb(),
    )


@router.message(UploadDocForm.waiting_file)
async def msg_admin_upload_wrong_type(message: Message) -> None:
    await message.answer("⚠️ Отправь именно файл (<code>.pdf</code>, <code>.md</code> или <code>.txt</code>) или /cancel.")
