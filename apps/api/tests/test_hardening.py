"""Production hardening: security headers, docs off in production, config fail-fast."""

import pytest

from app.config import get_settings
from app.main import _check_config, create_app


async def test_security_headers(client):
    resp = await client.get("/health")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in resp.headers  # development


def test_production_hides_docs_and_requires_config(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "environment", "production")
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    assert "/docs" not in paths and "/openapi.json" not in paths
    monkeypatch.setattr(s, "public_web_url", "http://localhost:3000")
    with pytest.raises(RuntimeError, match="PUBLIC_WEB_URL"):
        _check_config()
    monkeypatch.setattr(s, "public_web_url", "https://app.example.com")
    monkeypatch.setattr(s, "supabase_url", "https://x.supabase.co")
    _check_config()
