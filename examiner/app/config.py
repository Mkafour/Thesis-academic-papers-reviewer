"""
Application configuration using Pydantic Settings.

All settings are loaded from environment variables (or .env file).
No real secrets have defaults - they must be provided via environment.
See .env.example for all required variables.
"""

from functools import lru_cache
from typing import Optional, List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with validation."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Environment
    ENV: str = Field(default="development", description="Environment: development, staging, production")

    # Security
    MAX_UPLOAD_MB: int = Field(default=50, description="Largest accepted upload, in MB")
    MAX_EXTRACTED_MB: int = Field(default=200, description="Zip-bomb cap: total uncompressed size, in MB")
    MAX_WORDS: int = Field(default=120000, description="Longest accepted document, in words")
    USE_REAL_SERVICES: bool = Field(default=False, description="Use database-backed project and document services (B1)")
    SECRET_KEY: str = Field(..., description="Secret key for signing session cookies (min 32 chars)")

    # Database
    DATABASE_URL: str = Field(
        default="sqlite:///./examiner.db",
        description="SQLAlchemy database URL (SQLite for MVP)"
    )

    # File storage
    STORAGE_DIR: str = Field(default="./storage", description="Private file storage directory (outside public path)")
    MAX_FILE_SIZE_MB: int = Field(default=20, description="Max upload size in MB")
    MAX_EXTRACTED_SIZE_MB: int = Field(default=200, description="Max extracted DOCX size in MB (zip bomb protection)")
    MAX_WORD_COUNT: int = Field(default=120000, description="Max word count for dissertation")
    MIN_TEXT_CHARS: int = Field(default=1000, description="Minimum extracted text characters to proceed")

    # Parsing
    PARSE_TIMEOUT_SECONDS: int = Field(default=120, description="Timeout for DOCX parsing")

    # Rate limiting
    RATE_LIMIT_PER_MINUTE_USER: int = Field(default=60, description="Per-user requests per minute")
    RATE_LIMIT_PER_MINUTE_IP: int = Field(default=120, description="Per-IP requests per minute")

    # Quotas
    DAILY_UPLOAD_QUOTA: int = Field(default=20, description="Max uploads per user per day")
    DAILY_AUDIT_QUOTA: int = Field(default=5, description="Max audits per user per day")
    DAILY_SPEND_CAP_USD: float = Field(default=0.0, description="Daily spend cap in USD (0 = unlimited)")

    # Job queue
    JOB_TOKEN_BUDGET: int = Field(default=50000, description="Max tokens per audit job")
    JOB_MAX_ATTEMPTS: int = Field(default=3, description="Max retry attempts for a job")
    MAX_QUEUE_LENGTH: int = Field(default=10, description="Max queued jobs system-wide")
    MAX_ACTIVE_JOBS_PER_USER: int = Field(default=1, description="Max concurrent running jobs per user")
    STALE_JOB_SECONDS: int = Field(default=300, description="Seconds before a running job is considered stale")

    # Job worker settings
    JOB_POLL_INTERVAL_SECONDS: int = Field(default=5, description="Worker poll interval in seconds")
    ENABLE_WORKER: bool = False
    MAX_CONCURRENT_JOBS: int = Field(default=1, description="Max concurrent jobs per worker")

    # LLM
    GLOBAL_LLM_KILL_SWITCH: bool = Field(default=False, description="Disable all LLM calls globally")
    SIMILARITY_SKIP_THRESHOLD: float = Field(default=0.98, description="Similarity threshold to skip re-extraction (0-1)")
    RETENTION_DAYS: int = Field(default=90, description="Days before project data is eligible for deletion")

    # LLM Provider
    LLM_PROVIDER: str = Field(default="openai", description="LLM provider: openai, anthropic, ollama")
    LLM_SMALL_MODEL: str = Field(default="gpt-4o-mini", description="Small tier model name")
    LLM_MID_MODEL: str = Field(default="gpt-4o", description="Mid tier model name")
    LLM_LARGE_MODEL: str = Field(default="gpt-4o", description="Large tier model name")
    OPENAI_API_KEY: Optional[str] = Field(default=None, description="OpenAI API key")
    ANTHROPIC_API_KEY: Optional[str] = Field(default=None, description="Anthropic API key")
    OLLAMA_BASE_URL: str = Field(default="http://localhost:11434", description="Ollama API base URL")
    OLLAMA_NUM_CTX: int = Field(default=8192, description="Ollama context window size")
    OLLAMA_KEEP_ALIVE: str = Field(default="5m", description="Ollama model keep-alive duration")
    LLM_TIMEOUT_SECONDS: int = Field(default=600, description="LLM request timeout in seconds")
    MAX_LLM_INPUT_TOKENS: int = Field(default=4000, description="Max input tokens per LLM call")
    MAX_LLM_OUTPUT_TOKENS: int = Field(default=2000, description="Max output tokens per LLM call")
    SPINE_MAX_TOKENS: int = Field(default=2000, description="Max tokens for spine summary")
    ALLOW_REMOTE_LLM: bool = Field(default=False, description="Allow non-loopback Ollama URLs")

    # Document storage
    DOCUMENT_STORAGE: str = Field(default="/tmp/examiner_documents", description="Document storage directory")

    # Auth (B6)
    ALLOWED_EMAILS: List[str] = Field(default=[], description="Allowed email addresses for invite-only access")

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters")
        return v

    @field_validator("ENV")
    @classmethod
    def validate_env(cls, v: str) -> str:
        allowed = {"development", "staging", "production"}
        if v not in allowed:
            raise ValueError(f"ENV must be one of {allowed}")
        return v

    @field_validator("LLM_PROVIDER")
    @classmethod
    def validate_llm_provider(cls, v: str) -> str:
        allowed = {"openai", "anthropic", "ollama", "mock"}
        if v not in allowed:
            raise ValueError(f"LLM_PROVIDER must be one of {allowed}")
        return v

    @field_validator("SIMILARITY_SKIP_THRESHOLD")
    @classmethod
    def validate_similarity(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("SIMILARITY_SKIP_THRESHOLD must be between 0.0 and 1.0")
        return v

    @property
    def is_development(self) -> bool:
        return self.ENV == "development"

    @property
    def is_production(self) -> bool:
        return self.ENV == "production"


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance for dependency injection."""
    return Settings()


settings = get_settings()
