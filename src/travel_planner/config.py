"""Paths and runtime settings, all overridable with environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path(os.getenv("TP_DATA_DIR", ROOT / "data"))
    state_dir: Path = Path(os.getenv("TP_STATE_DIR", ROOT / ".state"))
    llm_model: str = os.getenv("TP_LLM_MODEL", "gpt-4.1-mini")
    llm_base_url: str | None = os.getenv("TP_LLM_BASE_URL") or None
    max_agent_steps: int = int(os.getenv("TP_MAX_STEPS", "8"))

    @property
    def destinations_csv(self) -> Path:
        return self.data_dir / "destinations.csv"

    @property
    def guides_dir(self) -> Path:
        return self.data_dir / "guides"

    @property
    def db_path(self) -> Path:
        return self.state_dir / "travel.db"

    @property
    def chroma_dir(self) -> Path:
        return self.state_dir / "chroma"

    @property
    def memory_db(self) -> Path:
        return self.state_dir / "memory.db"


def get_settings() -> Settings:
    s = Settings()
    s.state_dir.mkdir(parents=True, exist_ok=True)
    return s
