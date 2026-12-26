"""Settings, read from environment variables or .env."""
from typing import Literal
from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Secure is the default, so a missing setting never enables the flaws.
    app_mode: Literal["vulnerable", "secure"] = "secure"
    database_url: str = (
        "postgresql+psycopg://securepay:local-demo-only@127.0.0.1:5432/securepay"
    )
    force_secure_cookie: bool = False
    session_minutes: int = 30

    # Login rate limit (secure mode)
    login_window_seconds: int = 300
    login_max_failures: int = 5
    login_max_failures_per_ip: int = 20

    # Local LLM
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout_seconds: int = 180

    @field_validator("ollama_url")
    @classmethod
    def ollama_must_be_local(cls, url: str) -> str:
        allowed = {"localhost", "127.0.0.1", "host.docker.internal"}
        if urlsplit(url).hostname not in allowed:
            raise ValueError("OLLAMA_URL must point to this computer")
        return url.rstrip("/")

    @property
    def is_secure(self) -> bool:
        return self.app_mode == "secure"


settings = Settings()
