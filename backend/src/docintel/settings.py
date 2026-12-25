"""Everything that differs between a laptop, a test run and production.

Every setting can be given as an environment variable with the prefix
``DOCINTEL_``, for example ``DOCINTEL_DATABASE_URL``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DOCINTEL_",
        env_file=("../.env", ".env"),
        env_ignore_empty=True,
        extra="ignore",
        frozen=True,
    )

    environment: Literal["development", "production"] = "development"
    log_json: bool = False
    database_url: str = "postgresql+psycopg://docintel:docintel@localhost:5432/docintel"
    database_pool: int = Field(default=10, ge=1)
    redis_url: str = "redis://localhost:6379/0"
    web_origins: tuple[str, ...] = ("http://localhost:3000",)
    """Origins that may send requests with a session cookie."""

    storage_dir: Path = Path("data/files")
    s3_bucket: str | None = None
    """When set, files go to this bucket instead of ``storage_dir``."""
    s3_endpoint_url: str | None = None
    s3_region: str | None = None
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None

    max_upload_mb: int = Field(default=250, ge=1)
    max_files_per_upload: int = Field(default=100, ge=1)
    max_request_mb: int = Field(default=1024, ge=1)
    """All files of one upload together."""
    max_pages: int = Field(default=5000, ge=1)

    ai_model: str | None = None
    """The AI model that reads the documents, as ``provider:model``."""
    ai_api_key: SecretStr | None = None
    """The key from that provider, whichever it is."""
    ai_base_url: str | None = None
    """Only for a server of one's own, or another way to reach the provider."""
    ai_requests_at_once: int = Field(default=8, ge=1)
    """In one process. Each one waits for its answer most of the time."""

    ocr_threads: int = Field(default=2, ge=1)
    model_dir: Path = Path(".cache/models")
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

    pages_per_job: int = Field(default=20, ge=1)
    invoices_per_job: int = Field(default=20, ge=1)
    max_attempts: int = Field(default=4, ge=1)
    """Failures in a row after which a job is given up. As long as it gets on, it goes on."""
    retry_delay_seconds: float = Field(default=5.0, ge=0)
    stalled_after_seconds: int = Field(default=300, ge=1)
    """A running job without a sign of life for this long is given to another worker."""

    session_hours: int = Field(default=12, ge=1)
    login_attempts_per_minute: int = Field(default=10, ge=1)
    requests_per_minute: int = Field(default=600, ge=1)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
