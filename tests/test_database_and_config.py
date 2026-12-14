from pathlib import Path

import pytest

from src.assistant import RagAssistantService
from src.config import ConfigError, Settings
from src.database import BotRepository
from src.knowledge_base import KnowledgeBase
from src.llm import BaseLLMClient
from src.main import build_dispatcher


class _DummyLLM(BaseLLMClient):
    async def generate(self, *, system_instruction: str, user_prompt: str) -> str:
        return "ok"


async def test_repository_and_dispatcher_wiring() -> None:
    kb = KnowledgeBase(Path(__file__).resolve().parent.parent / "knowledge")
    kb.reload()

    async with BotRepository(":memory:") as repo:
        await repo.upsert_user(10, "artur", "Артур")
        await repo.add_message(10, "user", "Привет")
        await repo.add_message(10, "assistant", "Здравствуйте")
        req_id = await repo.create_manager_request(
            user_id=10,
            username="artur",
            contact="+7 999 000-00-00",
            question="Расчёт партии 1000 шт",
        )
        assert req_id == 1

        stats = await repo.get_stats()
        assert stats.total_users == 1
        assert stats.total_questions == 1
        assert stats.total_manager_requests == 1

        await repo.clear_history(10)
        assert await repo.get_recent_messages(10) == []

        svc = RagAssistantService(kb=kb, llm=_DummyLLM(), repo=repo, company_name="CloudBox")
        dp = build_dispatcher(
            repo=repo,
            kb=kb,
            assistant=svc,
            company_name="CloudBox",
            admin_ids=frozenset({10}),
        )
        assert [r.name for r in dp.sub_routers] == ["admin", "client"]


def test_settings_validation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for var in ("BOT_TOKEN", "GEMINI_API_KEY", "OPENAI_API_KEY", "LLM_PROVIDER", "ADMIN_IDS"):
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(ConfigError):
        Settings.from_env(env_file=None)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "BOT_TOKEN=111:TEST\nADMIN_IDS=42\nLLM_PROVIDER=gemini\nGEMINI_API_KEY=AIzaTestKey\n",
        encoding="utf-8",
    )
    settings = Settings.from_env(env_file=env_file)
    assert settings.llm_provider == "gemini"
    assert settings.gemini_model == "gemini-4-hydrogen"
    assert settings.admin_ids == frozenset({42})
