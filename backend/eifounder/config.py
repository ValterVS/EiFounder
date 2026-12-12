from datetime import date
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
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
    founder_text_model: str = "gpt-5-mini"
    founder_allowed_text_models: str = "gpt-5-mini"
    founder_context_limit: int = Field(default=12000, ge=4096, le=64000)
    founder_message_limit: int = Field(default=4000, ge=100, le=4000)
    founder_output_tokens: int = Field(default=1200, ge=128, le=4000)
    founder_timeout_seconds: int = Field(default=45, ge=2, le=120)
    founder_global_concurrency: int = Field(default=4, ge=1, le=32)
    founder_account_concurrency: int = Field(default=2, ge=1, le=8)
    founder_business_concurrency: int = Field(default=2, ge=1, le=8)
    founder_account_daily_requests: int = Field(default=60, ge=1, le=1000)
    founder_business_daily_requests: int = Field(default=40, ge=1, le=1000)
    founder_account_minute_requests: int = Field(default=8, ge=1, le=60)
    founder_price_model: str = ""
    founder_price_date: date | None = None
    founder_input_price_microusd_per_million: int = Field(default=0, ge=0, le=10**12)
    founder_output_price_microusd_per_million: int = Field(default=0, ge=0, le=10**12)
    founder_global_daily_budget_microusd: int = Field(default=0, ge=0, le=10**12)
    founder_account_daily_budget_microusd: int = Field(default=0, ge=0, le=10**12)
    founder_business_daily_budget_microusd: int = Field(default=0, ge=0, le=10**12)


settings = Settings()
SESSION_COOKIE = "eifounder_session"
