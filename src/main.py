from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from src.assistant import RagAssistantService
from src.config import ConfigError, Settings
from src.database import BotRepository
from src.handlers import admin, client
from src.knowledge_base import KnowledgeBase
from src.llm import BaseLLMClient, create_llm_client


def build_dispatcher(
    *,
    repo: BotRepository,
    kb: KnowledgeBase,
    assistant: RagAssistantService,
    company_name: str,
    admin_ids: frozenset[int],
) -> Dispatcher:
    dp = Dispatcher()
    dp["repo"] = repo
    dp["kb"] = kb
    dp["assistant"] = assistant
    dp["company_name"] = company_name
    dp["admin_ids"] = admin_ids

    dp.include_router(admin.router)
    dp.include_router(client.router)
    return dp


async def run_bot(settings: Settings) -> None:
    kb = KnowledgeBase(settings.knowledge_dir)
    docs_cnt, chunks_cnt = kb.reload()
    llm: BaseLLMClient = create_llm_client(settings)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    async with BotRepository(settings.db_path) as repo:
        assistant = RagAssistantService(
            kb=kb,
            llm=llm,
            repo=repo,
            company_name=settings.company_name,
            top_k=settings.top_k_chunks,
            history_turns=settings.history_turns,
        )
        dp = build_dispatcher(
            repo=repo,
            kb=kb,
            assistant=assistant,
            company_name=settings.company_name,
            admin_ids=settings.admin_ids,
        )
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="Начать диалог"),
                BotCommand(command="reset", description="Сбросить контекст"),
                BotCommand(command="cancel", description="Отменить действие"),
                BotCommand(command="admin", description="Админ-панель"),
            ]
        )
        logging.getLogger(__name__).info(
            "ИИ-бот запущен для «%s» | провайдер=%s | база=%d док. (%d чанков)",
            settings.company_name,
            settings.llm_provider,
            docs_cnt,
            chunks_cnt,
        )
        try:
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
        finally:
            await llm.close()
            await bot.session.close()


def main() -> None:
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(f"Ошибка конфигурации: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    try:
        asyncio.run(run_bot(settings))
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
