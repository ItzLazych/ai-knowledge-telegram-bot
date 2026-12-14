from __future__ import annotations

from dataclasses import dataclass

from src.database import BotRepository, ChatMessage
from src.knowledge_base import KnowledgeBase
from src.llm import BaseLLMClient


@dataclass(frozen=True, slots=True)
class AssistantReply:
    answer: str
    sources: tuple[str, ...]
    used_knowledge: bool


class RagAssistantService:
    """Grounds LLM answers strictly on retrieved KnowledgeBase chunks + user dialogue history."""

    def __init__(
        self,
        *,
        kb: KnowledgeBase,
        llm: BaseLLMClient,
        repo: BotRepository,
        company_name: str,
        top_k: int = 4,
        history_turns: int = 6,
    ) -> None:
        self._kb = kb
        self._llm = llm
        self._repo = repo
        self._company_name = company_name
        self._top_k = top_k
        self._history_turns = history_turns

    async def answer(self, *, user_id: int, question: str) -> AssistantReply:
        hits = self._kb.search(question, top_k=self._top_k)
        history = await self._repo.get_recent_messages(user_id, limit=self._history_turns * 2)

        if not hits:
            fallback = (
                f"В базе знаний «{self._company_name}» нет точного ответа на этот вопрос.\n\n"
                "Нажми кнопку «📞 Позвать менеджера» ниже — специалист свяжется с тобой и уточнит детали."
            )
            await self._repo.add_message(user_id, "user", question)
            await self._repo.add_message(user_id, "assistant", fallback)
            return AssistantReply(answer=fallback, sources=(), used_knowledge=False)

        context_blocks = [
            f"[Источник: {hit.chunk.doc_name}]\n{hit.chunk.text}"
            for hit in hits
        ]
        sources = tuple(dict.fromkeys(hit.chunk.doc_name for hit in hits))

        system_instruction = (
            f"Ты вежливый и лаконичный ИИ-консультант компании «{self._company_name}» в Telegram.\n"
            "ПРАВИЛА:\n"
            "1. Отвечай строго на основе переданных фрагментов базы знаний. Не выдумывай цены, сроки и условия.\n"
            "2. Пиши понятно, структурированно и кратко (обычно 3–8 строк), на русском языке.\n"
            "3. Если в базе знаний нет точного ответа на часть вопроса, честно напиши об этом и предложи нажать кнопку «Позвать менеджера».\n"
            "4. Не используй сложный Markdown — пиши обычным чистым текстом с дефисами для списков."
        )

        prompt_parts: list[str] = [
            "=== ФРАГМЕНТЫ БАЗЫ ЗНАНИЙ ===",
            "\n\n---\n\n".join(context_blocks),
        ]
        if history:
            prompt_parts.append("\n=== ИСТОРИЯ ДИАЛОГА ===")
            for msg in history[-self._history_turns * 2 :]:
                label = "Клиент" if msg.role == "user" else "Ассистент"
                prompt_parts.append(f"{label}: {msg.content}")

        prompt_parts.append(f"\n=== НОВЫЙ ВОПРОС КЛИЕНТА ===\n{question}")
        user_prompt = "\n".join(prompt_parts)

        reply_text = await self._llm.generate(
            system_instruction=system_instruction,
            user_prompt=user_prompt,
        )
        await self._repo.add_message(user_id, "user", question)
        await self._repo.add_message(user_id, "assistant", reply_text)
        return AssistantReply(answer=reply_text, sources=sources, used_knowledge=True)
