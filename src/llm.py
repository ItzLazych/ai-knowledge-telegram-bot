from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

import httpx
from google import genai

from src.config import Settings


class LLMError(RuntimeError):
    """Raised when the upstream LLM provider fails to produce a reply."""


class BaseLLMClient(ABC):
    @abstractmethod
    async def generate(self, *, system_instruction: str, user_prompt: str) -> str:
        """Generates a single grounded response from system + user prompts."""

    async def close(self) -> None:
        return None


class GeminiLLMClient(BaseLLMClient):
    """Official google-genai Interactions API client (Gemini 4 Hydrogen by default)."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-4-hydrogen",
        max_output_tokens: int = 800,
    ) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._max_output_tokens = max_output_tokens

    async def generate(self, *, system_instruction: str, user_prompt: str) -> str:
        def _call() -> str:
            interaction = self._client.interactions.create(
                model=self._model,
                system_instruction=system_instruction,
                input=user_prompt,
                generation_config={"max_output_tokens": self._max_output_tokens},
                store=False,
            )
            return (interaction.output_text or "").strip()

        try:
            text = await asyncio.to_thread(_call)
        except Exception as exc:
            raise LLMError(f"Ошибка Gemini API: {exc}") from exc
        if not text:
            raise LLMError("Gemini API вернул пустой ответ.")
        return text


class OpenAICompatibleLLMClient(BaseLLMClient):
    """Lightweight async client for OpenAI, DeepSeek, OpenRouter, or local Ollama."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        max_tokens: int = 800,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._max_tokens = max_tokens
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(40.0),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        )

    async def generate(self, *, system_instruction: str, user_prompt: str) -> str:
        payload = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            resp = await self._http.post(f"{self._base_url}/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"].strip()
        except Exception as exc:
            raise LLMError(f"Ошибка OpenAI-совместимого API: {exc}") from exc
        if not text:
            raise LLMError("Провайдер LLM вернул пустой ответ.")
        return text

    async def close(self) -> None:
        await self._http.aclose()


def create_llm_client(settings: Settings) -> BaseLLMClient:
    if settings.llm_provider == "gemini":
        return GeminiLLMClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
        )
    return OpenAICompatibleLLMClient(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        model=settings.openai_model,
    )
