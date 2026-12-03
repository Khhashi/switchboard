"""Settings. Secrets come from the server environment and are never returned to clients."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./switchboard.db"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Used to encrypt integration credentials at rest (Fernet). Required in production.
    app_secret_key: SecretStr | None = None
    environment: str = "development"
    # Public address of the web app, used for links in notifications.
    app_url: str = "http://localhost:3000"
    notify_timeout_seconds: float = 5.0
    # MCP servers. Private/local addresses are refused unless this is on (never in production).
    mcp_allow_private_hosts: bool = False
    mcp_max_servers: int = 10
    mcp_max_tools_per_server: int = 50

    # Accounts and sessions
    session_hours: int = 12
    # If set, creating the first organisation requires this token (always required in production).
    setup_token: SecretStr | None = None
    # Session cookie gets the Secure flag; defaults to on in production.
    cookie_secure: bool | None = None
    login_attempts_per_15min: int = 10
    retention_days_default: int = 30
    password_min_length: int = 12

    anthropic_api_key: SecretStr | None = None
    default_model: str = "claude-sonnet-5-5"
    allowed_models: list[str] = Field(default_factory=lambda: ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"])
    llm_timeout_seconds: float = 60.0

    # Agent run limits
    max_steps_limit: int = 20
    run_timeout_seconds: int = 120
    max_tool_output_chars: int = 12_000
    max_message_chars: int = 8_000
    max_output_tokens: int = 2048
    runs_per_minute: int = 20
    http_timeout_seconds: float = 15.0

    @property
    def secure_cookies(self) -> bool:
        return self.environment == "production" if self.cookie_secure is None else self.cookie_secure

    @property
    def ai_enabled(self) -> bool:
        return bool(self.anthropic_api_key and self.anthropic_api_key.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    return Settings()
