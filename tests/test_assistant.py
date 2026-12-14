from pathlib import Path

from src.assistant import RagAssistantService
from src.database import BotRepository
from src.knowledge_base import KnowledgeBase
from src.llm import BaseLLMClient


class MockLLMClient(BaseLLMClient):
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def generate(self, *, system_instruction: str, user_prompt: str) -> str:
        self.calls.append((system_instruction, user_prompt))
        return "Маркировка «Честный ЗНАК» стоит 15 ₽ за единицу."


async def test_assistant_grounds_on_kb_and_tracks_history() -> None:
    kb = KnowledgeBase(Path(__file__).resolve().parent.parent / "knowledge")
    kb.reload()
    llm = MockLLMClient()

    async with BotRepository(":memory:") as repo:
        svc = RagAssistantService(kb=kb, llm=llm, repo=repo, company_name="CloudBox Fulfillment")

        reply1 = await svc.answer(user_id=777, question="Сколько стоит маркировка Честный ЗНАК?")
        assert reply1.used_knowledge is True
        assert "01_pricing_and_tariffs.md" in reply1.sources
        assert "15 ₽" in reply1.answer
        assert len(llm.calls) == 1
        assert "ФРАГМЕНТЫ БАЗЫ ЗНАНИЙ" in llm.calls[0][1]

        # Второй ход должен включать историю первого диалога
        reply2 = await svc.answer(user_id=777, question="А какие тарифы на хранение на складе?")
        assert reply2.used_knowledge is True
        assert "ИСТОРИЯ ДИАЛОГА" in llm.calls[1][1]

        # Вопрос вне базы знаний не дёргает LLM впустую и предлагает менеджера
        reply3 = await svc.answer(user_id=777, question="Кто выиграл чемпионат мира по футболу 1998?")
        assert reply3.used_knowledge is False
        assert reply3.sources == ()
        assert "Позвать менеджера" in reply3.answer
        assert len(llm.calls) == 2
