from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    release_environment: Literal["development", "test", "staging", "production"] = "development"
    release_instance_id: str = Field(default="", max_length=80)
    database_url: SecretStr
    cookie_secure: bool = True
    session_hours: int = Field(default=168, ge=1, le=720)

    research_allow_test_provider: bool = False
    research_allow_external: bool = False
    research_timeout_seconds: int = Field(default=25, ge=2, le=60)
    research_max_tool_calls: int = Field(default=1, ge=1, le=3)
    research_max_queries: int = Field(default=3, ge=1, le=8)
    research_output_tokens: int = Field(default=1200, ge=300, le=2500)

    founder_text_provider: Literal["disabled", "openai", "test"] = "disabled"
    founder_allow_test_provider: bool = False
    founder_allow_external_text: bool = False
    founder_allow_external_voice: bool = False
    founder_voice_model: str = "gpt-realtime-mini"
    openai_api_key: SecretStr | None = None
    founder_text_model: str = "gpt-6.1-terra"
    founder_allowed_text_models: str = "gpt-6.1-terra"
    founder_context_limit: int = Field(default=16000, ge=4096, le=64000)
    founder_message_limit: int = Field(default=4000, ge=100, le=4000)
    founder_output_tokens: int = Field(default=2000, ge=128, le=4000)
    founder_timeout_seconds: int = Field(default=45, ge=2, le=120)
    founder_global_concurrency: int = Field(default=4, ge=1, le=32)
    founder_account_concurrency: int = Field(default=2, ge=1, le=8)
    founder_business_concurrency: int = Field(default=2, ge=1, le=8)
    founder_account_daily_requests: int = Field(default=60, ge=1, le=1000)
    founder_business_daily_requests: int = Field(default=40, ge=1, le=1000)
    founder_account_minute_requests: int = Field(default=8, ge=1, le=60)
    founder_pilot_instance: str = Field(default="", max_length=80)
    founder_pilot_business_id: UUID | None = None
    founder_pilot_request_id: UUID | None = None
    founder_pilot_expires_at: AwareDatetime | None = None
    founder_pilot_max_microusd: int = Field(default=0, ge=0, le=10**7)
    founder_price_model: str = ""
    founder_price_date: date | None = None
    founder_input_price_microusd_per_million: int = Field(default=0, ge=0, le=10**12)
    founder_output_price_microusd_per_million: int = Field(default=0, ge=0, le=10**12)
    founder_global_daily_budget_microusd: int = Field(default=0, ge=0, le=10**12)
    founder_account_daily_budget_microusd: int = Field(default=0, ge=0, le=10**12)
    founder_business_daily_budget_microusd: int = Field(default=0, ge=0, le=10**12)

    @model_validator(mode="after")
    def validate_deployment(self):
        if self.release_environment not in {"staging", "production"}:
            return self
        if not self.cookie_secure:
            raise ValueError("HTTPS and secure cookies are required")
        if (
            self.founder_text_provider == "test"
            or self.founder_allow_test_provider
            or self.research_allow_test_provider
        ):
            raise ValueError("Simulated providers are disabled in this environment")
        try:
            url = make_url(self.database_url.get_secret_value())
            password = url.password or ""
        except (ArgumentError, ValueError, TypeError):
            raise ValueError("Invalid database configuration") from None
        if len(password) < 20 or password in {
            "change_me_local_only",
            "replace-with-random-password",
        }:
            raise ValueError("A strong database password is required")
        return self


settings = Settings()
SESSION_COOKIE = "eifounder_session"
