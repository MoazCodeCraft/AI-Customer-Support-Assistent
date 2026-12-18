"""Configuration for the AI Customer Support Assistant."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables with safe defaults."""

    base_dir: Path = BASE_DIR
    kb_dir: Path = BASE_DIR / "knowledge_base"
    data_dir: Path = BASE_DIR / "data"
    db_path: Path = BASE_DIR / "data" / "support_assistant.db"
    web_dir: Path = BASE_DIR / "web"

    host: str = os.getenv("SUPPORT_HOST", "127.0.0.1")
    port: int = int(os.getenv("SUPPORT_PORT", "8000"))

    # Chunking parameters
    max_chunk_chars: int = int(os.getenv("RAG_MAX_CHUNK_CHARS", "900"))
    chunk_overlap_chars: int = int(os.getenv("RAG_CHUNK_OVERLAP_CHARS", "140"))

    # Retrieval & confidence thresholds
    top_k: int = int(os.getenv("RAG_TOP_K", "4"))
    high_confidence_threshold: float = float(os.getenv("RAG_HIGH_CONFIDENCE", "0.52"))
    medium_confidence_threshold: float = float(os.getenv("RAG_MEDIUM_CONFIDENCE", "0.28"))
    history_window_turns: int = int(os.getenv("CHAT_HISTORY_TURNS", "6"))

    # Optional LLM settings (falls back to built-in extractive mode when absent)
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    gemini_api_key: str = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "").strip()
    llm_model: str = os.getenv("RAG_LLM_MODEL", "").strip()

    @property
    def active_llm_provider(self) -> str:
        """Return the configured LLM provider name or 'local-extractive'."""
        if self.gemini_api_key:
            return "gemini"
        if self.openai_api_key:
            return "openai"
        if self.anthropic_api_key:
            return "anthropic"
        return "local-extractive"


settings = Settings()
