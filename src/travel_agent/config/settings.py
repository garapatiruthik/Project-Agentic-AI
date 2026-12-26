from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class MCPServerConfig(BaseModel):
    command: str
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: float | None = Field(default=None, gt=0)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Travel Planner"
    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    tavily_api_key: SecretStr | None = None
    mcp_servers: dict[str, MCPServerConfig] = Field(default_factory=dict)
    sqlite_path: Path | None = None
    mcp_timeout_seconds: float = Field(default=15.0, gt=0)
    mcp_retries: int = Field(default=2, ge=0, le=5)
    mcp_circuit_failures: int = Field(default=3, ge=1)
    mcp_circuit_reset_seconds: float = Field(default=30.0, gt=0)

    @field_validator("groq_api_key", "tavily_api_key", mode="before")
    @classmethod
    def empty_secret_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
