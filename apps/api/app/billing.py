"""Stripe billing over its REST API: Checkout, the customer portal and webhooks."""

import hashlib
import hmac
import time
from typing import Any

import httpx

from app.config import get_settings

API = "https://api.stripe.com/v1"


class BillingError(Exception):
    """A Stripe call failed; the message is safe to show."""


def enabled() -> bool:
    return bool(get_settings().stripe_secret_key)


def http_client() -> httpx.AsyncClient:
    """All Stripe traffic goes through here (tests swap in a mock transport)."""
    return httpx.AsyncClient(timeout=30)


async def call(method: str, path: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    key = get_settings().stripe_secret_key
    if not key:
        raise BillingError("Payments are not configured on this server.")
    async with http_client() as client:
        try:
            resp = await client.request(
                method,
                f"{API}{path}",
                data=data if method != "GET" else None,
                params=data if method == "GET" else None,
                headers={"Authorization": f"Bearer {key}"},
            )
        except httpx.HTTPError as exc:
            raise BillingError(f"Could not reach Stripe: {type(exc).__name__}") from exc
    body: dict[str, Any] = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        message = (body.get("error") or {}).get("message") or f"HTTP {resp.status_code}"
        raise BillingError(f"Stripe: {message}")
    return body


def verify_signature(payload: bytes, header: str, secret: str, tolerance: int = 300) -> None:
    """Check a Stripe-Signature header (v1 HMAC-SHA256 over "timestamp.payload")."""
    parts: dict[str, list[str]] = {}
    for item in header.split(","):
        k, _, v = item.strip().partition("=")
        parts.setdefault(k, []).append(v)
    try:
        timestamp = int(parts["t"][0])
    except (KeyError, ValueError) as exc:
        raise BillingError("Malformed Stripe-Signature header") from exc
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in parts.get("v1", [])):
        raise BillingError("Invalid signature")
    if abs(time.time() - timestamp) > tolerance:
        raise BillingError("Signature timestamp outside the tolerance window")


STATUS = {
    "active": "active",
    "trialing": "trialing",
    "past_due": "past_due",
    "unpaid": "past_due",
    "paused": "past_due",
    "incomplete": "incomplete",
    "incomplete_expired": "canceled",
    "canceled": "canceled",
}
