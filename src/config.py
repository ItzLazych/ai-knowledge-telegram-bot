from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


class ConfigError(ValueError):
    """Raised when required environment variables are missing or invalid."""


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    admin_ids: frozenset[int]
    company_name: str
    llm_provider: str
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_base_url: str
    openai_model: str
    knowledge_dir: Path
    db_path: Path
    top_k_chunks: int = 4
    history_turns: int = 6
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env_file: Path | str | None = ".env") -> Settings:
        if env_file is not None:
            load_dotenv(env_file)

        bot_token = os.getenv("BOT_TOKEN", "").strip()
        if not bot_token or "REPLACE_WITH_YOUR_BOT_TOKEN" in bot_token:
            raise ConfigError("Не задан BOT_TOKEN в .env.")

        raw_admins = os.getenv("ADMIN_IDS", "").strip()
        admin_ids: set[int] = set()
        for chunk in raw_admins.split(","):
            item = chunk.strip()
            if not item:
                continue
            if not item.lstrip("-").isdigit():
                raise ConfigError(f"Некорректный ID в ADMIN_IDS: {item!r}")
            admin_ids.add(int(item))

        provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
        if provider not in {"gemini", "openai"}:
            raise ConfigError(f"LLM_PROVIDER должен быть 'gemini' или 'openai', получено: {provider!r}")

        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        openai_key = os.getenv("OPENAI_API_KEY", "").strip()
        if provider == "gemini" and (not gemini_key or "REPLACE_WITH" in gemini_key):
            raise ConfigError("Для LLM_PROVIDER=gemini необходимо указать GEMINI_API_KEY в .env.")
        if provider == "openai" and not openai_key:
            raise ConfigError("Для LLM_PROVIDER=openai необходимо указать OPENAI_API_KEY в .env.")

        return cls(
            bot_token=bot_token,
            admin_ids=frozenset(admin_ids),
            company_name=os.getenv("COMPANY_NAME", "CloudBox Fulfillment").strip() or "CloudBox Fulfillment",
            llm_provider=provider,
            gemini_api_key=gemini_key,
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen",
            openai_api_key=openai_key,
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
            knowledge_dir=Path(os.getenv("KNOWLEDGE_DIR", "knowledge")).expanduser(),
            db_path=Path(os.getenv("DB_PATH", "storage/rag_bot.db")).expanduser(),
            top_k_chunks=max(int(os.getenv("TOP_K_CHUNKS", "4")), 1),
            history_turns=max(int(os.getenv("HISTORY_TURNS", "6")), 1),
            log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        )
