from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, read from environment variables (or .env)."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    environment: str = "development"
    database_url: str = "postgresql://postgres:postgres@localhost:5432/postgres"

    # Supabase Auth. Set SUPABASE_JWT_SECRET for projects that sign with the
    # legacy shared secret (HS256); otherwise tokens are verified against the
    # project's public JWKS at SUPABASE_URL.
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    jwt_audience: str = "authenticated"

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    public_web_url: str = "http://localhost:3000"

    rate_limit_per_minute: int = 120
    invitation_ttl_days: int = 7


@lru_cache
def get_settings() -> Settings:
    return Settings()
