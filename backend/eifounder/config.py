from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    cookie_secure: bool = True
    session_hours: int = Field(default=168, ge=1, le=720)


settings = Settings()
SESSION_COOKIE = "eifounder_session"
