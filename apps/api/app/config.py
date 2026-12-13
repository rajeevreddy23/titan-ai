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

    # AI providers. Without any key, TITAN runs the offline demo model and
    # labels every output as a placeholder.
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    default_model: str = "claude-opus-5-5"

    # Orchestration guard rails.
    max_plan_tasks: int = 10
    max_revision_rounds: int = 1
    worker_concurrency: int = 4
    worker_poll_seconds: float = 1.0
    job_max_attempts: int = 3
    # Run the worker inside the API process (simple single-service deploys).
    run_embedded_worker: bool = False

    # File storage: "database" (default, for development) or "supabase".
    storage_backend: str = "database"
    supabase_service_role_key: str = ""
    storage_bucket: str = "titan-files"
    max_upload_mb: int = 25

    # Secret used to encrypt integration credentials (Fernet key, base64).
    encryption_key: str = ""

    # Public URL of this API (OAuth redirect URIs point here).
    public_api_url: str = "http://localhost:8000"
    # OAuth apps for integrations that require OAuth (Google Drive, Gmail).
    google_client_id: str = ""
    google_client_secret: str = ""
    shopify_api_version: str = "2026-10"

    # Stripe billing (optional). Plans are sold through Stripe Checkout when set.
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""

    # Web push (VAPID). Optional.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:admin@example.com"

    @property
    def has_model_keys(self) -> bool:
        return bool(self.anthropic_api_key or self.gemini_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
