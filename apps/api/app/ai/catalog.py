"""Model catalogue and provider selection."""

from dataclasses import dataclass
from decimal import Decimal

from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.providers.demo_provider import DemoProvider
from app.ai.providers.gemini_provider import GeminiProvider
from app.ai.types import Provider, Usage
from app.config import get_settings
from app.db import Connection

DEMO_MODEL = "titan-demo"


@dataclass
class ModelInfo:
    id: str
    provider: str
    label: str
    input_price: Decimal | None
    output_price: Decimal | None
    supports_web_search: bool

    def estimate_cost(self, usage: Usage) -> Decimal | None:
        if self.input_price is None or self.output_price is None:
            return None
        return (
            Decimal(usage.input_tokens) * self.input_price + Decimal(usage.output_tokens) * self.output_price
        ) / Decimal(1_000_000)


async def get_model(conn: Connection, model_id: str) -> ModelInfo:
    row = await conn.fetchrow(
        """select id, provider, label, input_price_per_mtok, output_price_per_mtok, supports_web_search
           from public.ai_models where id = $1""",
        model_id,
    )
    if row is None:
        row = await conn.fetchrow(
            """select id, provider, label, input_price_per_mtok, output_price_per_mtok, supports_web_search
               from public.ai_models where id = $1""",
            DEMO_MODEL,
        )
    assert row is not None
    return ModelInfo(row[0], row[1], row[2], row[3], row[4], row[5])


def provider_available(provider: str) -> bool:
    settings = get_settings()
    if provider == "anthropic":
        return bool(settings.anthropic_api_key)
    if provider == "gemini":
        return bool(settings.gemini_api_key)
    return provider == "demo"


async def resolve(conn: Connection, model_id: str) -> tuple[ModelInfo, Provider]:
    """Return the model to use and its provider, falling back to the demo model when its key is missing."""
    info = await get_model(conn, model_id)
    if not provider_available(info.provider):
        info = await get_model(conn, DEMO_MODEL)
    return info, make_provider(info.provider)


def make_provider(provider: str) -> Provider:
    settings = get_settings()
    if provider == "anthropic":
        return AnthropicProvider(settings.anthropic_api_key)
    if provider == "gemini":
        return GeminiProvider(settings.gemini_api_key)
    return DemoProvider()
