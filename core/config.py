from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # The owner URL (DATABASE_URL) is read only by Alembic; the running app never holds owner credentials.
    app_database_url: str
    daelys_app_password: SecretStr | None = None
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: SecretStr = Field(min_length=32)
    jwt_ttl_minutes: int = Field(default=60, ge=1, le=24 * 60)
    login_rate_limit_per_minute: int = Field(default=10, ge=1)
    cookie_secure: bool = False

    seed_user_password: SecretStr | None = None
    seed_github_installation_id: str | None = None

    github_webhook_secret: SecretStr | None = None
    github_app_id: str | None = None
    github_app_private_key_path: str | None = None
    github_api_url: str = "https://api.github.com"

    # self_hosted: one team's own copy (first-run setup, then invites). hosted: open signup, many workspaces.
    daelys_mode: Literal["self_hosted", "hosted"] = "self_hosted"
    signup_rate_limit_per_hour: int = Field(default=5, ge=1)
    demo_public: bool = False  # anyone may enter the demo workspace in one click (a public portfolio demo)
    daelys_secrets_key: SecretStr | None = None  # any long random string; encrypts workspace API keys

    anthropic_api_key: SecretStr | None = None
    anthropic_api_base: str = "https://api.anthropic.com"
    gemini_api_key: SecretStr | None = None
    gemini_api_base: str = "https://generativelanguage.googleapis.com"
    llm_routes: str = "anthropic:claude-opus-5-5,anthropic:claude-sonnet-5-5"
    llm_timeout_seconds: float = Field(default=180.0, gt=0)
    llm_rate_limit_per_minute: int = Field(default=20, ge=1)

    # Free tier: the operator's own Gemini key, shared by workspaces under hard daily caps.
    free_tier_gemini_api_key: SecretStr | None = None
    free_tier_model: str = "gemini-2.5-flash"
    free_tier_daily_calls_per_workspace: int = Field(default=40, ge=1)
    free_tier_daily_calls_total: int = Field(default=200, ge=1)

    run_worker_in_api: bool = False  # one process for API and jobs (fits a single free web service)

    voyage_api_key: SecretStr | None = None
    embedding_model: str = "voyage-3.5"

    notiv_path: str | None = None

    smtp_host: str | None = None
    smtp_port: int = 1025
    smtp_from: str = "daelys@localhost"
    smtp_username: str | None = None  # set for a real relay: STARTTLS, then login
    smtp_password: SecretStr | None = None

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
