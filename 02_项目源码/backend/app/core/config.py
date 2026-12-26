"""Application configuration loaded from environment variables only."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[3]
WORKSPACE = ROOT.parent if ROOT.name == "02_项目源码" else ROOT
load_dotenv(WORKSPACE / ".env")
RUNTIME_DIR = Path(os.getenv("HOUSEMIND_RUNTIME_DIR", str(ROOT / "backend" / "data"))).expanduser().resolve()


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "HouseMind AI"
    app_version: str = "1.7.0"
    env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    host: str = field(default_factory=lambda: os.getenv("HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "8000")))
    root: Path = ROOT
    artifact_dir: Path = ROOT / "ml" / "artifacts"
    knowledge_dir: Path = ROOT / "knowledge_base"
    data_dir: Path = RUNTIME_DIR
    upload_dir: Path = RUNTIME_DIR / "uploads"
    chroma_dir: Path = RUNTIME_DIR / "chroma"
    database_url: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL", f"sqlite:///{RUNTIME_DIR / 'housemind.db'}")
    )
    cors_origins: list[str] = field(
        default_factory=lambda: [
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173",
            ).split(",")
            if origin.strip()
        ]
    )
    deepseek_api_key: str = field(default_factory=lambda: os.getenv("DEEPSEEK_API_KEY", "").strip())
    deepseek_base_url: str = field(
        default_factory=lambda: os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    )
    deepseek_model: str = field(default_factory=lambda: os.getenv("DEEPSEEK_MODEL", "deepseek-flash").strip())
    deepseek_audit_model: str = field(default_factory=lambda: os.getenv("DEEPSEEK_AUDIT_MODEL", "deepseek-v4-pro").strip())
    deepseek_vision: bool = field(default_factory=lambda: _bool("DEEPSEEK_VISION"))
    vision_api_key: str = field(default_factory=lambda: os.getenv("VISION_API_KEY", "").strip())
    vision_base_url: str = field(
        default_factory=lambda: os.getenv(
            "VISION_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
        ).rstrip("/")
    )
    vision_model: str = field(default_factory=lambda: os.getenv("VISION_MODEL", "qwen3-vl-plus"))
    rag_top_k: int = field(default_factory=lambda: int(os.getenv("RAG_TOP_K", "6")))
    max_upload_mb: int = field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "8")))
    agent_rate_limit: int = field(default_factory=lambda: int(os.getenv("AGENT_RATE_LIMIT_PER_MINUTE", "30")))

    @property
    def llm_enabled(self) -> bool:
        return bool(self.deepseek_api_key)

    @property
    def flash_vision(self) -> bool:
        return (not self.vision_api_key and self.deepseek_vision and self.llm_enabled
                and self.deepseek_model == "deepseek-flash"
                and self.deepseek_base_url in {"https://api.deepseek.com", "https://api.deepseek.com/v1"})

    @property
    def vision_remote_enabled(self) -> bool:
        return bool(self.vision_api_key) or self.flash_vision

    @property
    def active_vision_model(self) -> str:
        return self.deepseek_model if self.flash_vision else self.vision_model

    @property
    def active_vision_url(self) -> str:
        return self.deepseek_base_url if self.flash_vision else self.vision_base_url

    @property
    def active_vision_key(self) -> str:
        return self.deepseek_api_key if self.flash_vision else self.vision_api_key

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.upload_dir, self.chroma_dir):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()
