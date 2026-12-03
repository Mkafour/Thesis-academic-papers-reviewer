# Phase UI-1: Pydantic settings from environment / .env
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    env: str = Field(default="development", validation_alias="ENV")
    secret_key: str = Field(validation_alias="SECRET_KEY")

    # Database (used from B1)
    database_url: str = Field(default="sqlite:///data/examiner.db", validation_alias="DATABASE_URL")

    # Storage (used from B2)
    storage_dir: str = Field(default="./storage", validation_alias="STORAGE_DIR")

    # Upload limits (used from B2)
    max_upload_mb: int = Field(default=20, validation_alias="MAX_UPLOAD_MB")
    max_extracted_mb: int = Field(default=200, validation_alias="MAX_EXTRACTED_MB")
    max_words: int = Field(default=120000, validation_alias="MAX_WORDS")

    # LLM tiers (used from B3)
    llm_tier_small_model: str = Field(default="", validation_alias="LLM_TIER_SMALL_MODEL")
    llm_tier_mid_model: str = Field(default="", validation_alias="LLM_TIER_MID_MODEL")
    llm_tier_large_model: str = Field(default="", validation_alias="LLM_TIER_LARGE_MODEL")
    llm_kill_switch: bool = Field(default=False, validation_alias="LLM_KILL_SWITCH")

    # Quotas (used from B1)
    daily_audit_quota: int = Field(default=5, validation_alias="DAILY_AUDIT_QUOTA")
    daily_spend_cap_usd: float = Field(default=10.0, validation_alias="DAILY_SPEND_CAP_USD")

    # Retention (used from B6)
    retention_days: int = Field(default=365, validation_alias="RETENTION_DAYS")

    # Google OAuth (used from B6)
    google_client_id: str = Field(default="", validation_alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field(default="", validation_alias="GOOGLE_CLIENT_SECRET")
    allowed_email_domains: str = Field(default="", validation_alias="ALLOWED_EMAIL_DOMAINS")

    @property
    def is_development(self) -> bool:
        return self.env == "development"

    @property
    def allowed_email_domains_list(self) -> list[str]:
        if not self.allowed_email_domains:
            return []
        return [d.strip().lower() for d in self.allowed_email_domains.split(",") if d.strip()]


settings = Settings()
