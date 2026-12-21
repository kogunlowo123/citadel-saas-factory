"""Stripe webhook handler."""

import hashlib
import hmac
import json
import time

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.core.config import settings
from app.core.database import async_session
from app.models.order import Order, OrderStatus
from app.models.user import User

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# Stripe's documented default: reject events whose timestamp is older than this.
SIGNATURE_TOLERANCE_SECONDS = 300


def verify_stripe_signature(
    payload: bytes,
    sig_header: str,
    secret: str,
    *,
    tolerance: int = SIGNATURE_TOLERANCE_SECONDS,
    now: float | None = None,
) -> bool:
    """Check a ``Stripe-Signature`` header against the raw request body.

    Implements Stripe's v1 scheme: HMAC-SHA256 over ``"{timestamp}.{payload}"``
    keyed with the endpoint's signing secret, compared in constant time, with a
    timestamp tolerance to limit replay.
    """
    if not secret or not sig_header:
        return False
    timestamp = ""
    candidates: list[str] = []
    for part in sig_header.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            timestamp = value
        elif key == "v1":
            candidates.append(value)
    if not timestamp.isdigit() or not candidates:
        return False
    current = time.time() if now is None else now
    if abs(current - int(timestamp)) > tolerance:
        return False
    signed = timestamp.encode() + b"." + payload
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in candidates)


@router.post("/stripe")
async def stripe_webhook(request: Request):
    """Handle Stripe webhook events. Unsigned or mis-signed events are rejected."""
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    if not settings.stripe_webhook_secret:
        # Fail closed: without a signing secret nothing can be authenticated.
        raise HTTPException(status_code=503, detail="Webhook signing secret is not configured")
    if not verify_stripe_signature(payload, sig_header, settings.stripe_webhook_secret):
        raise HTTPException(status_code=400, detail="Invalid signature")
    try:
        event = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid payload") from exc
    event_type = event.get("type", "")
    data = event.get("data", {}).get("object", {})
    async with async_session() as db:
        if event_type == "payment_intent.succeeded":
            pi_id = data.get("id")
            result = await db.execute(select(Order).where(Order.stripe_payment_intent_id == pi_id))
            order = result.scalar_one_or_none()
            if order:
                order.status = OrderStatus.paid
                await db.commit()
        elif event_type == "customer.subscription.updated":
            customer_id = data.get("customer")
            status = data.get("status")
            result = await db.execute(select(User).where(User.stripe_customer_id == customer_id))
            user = result.scalar_one_or_none()
            if user:
                user.subscription_status = status
                await db.commit()
    return {"received": True}
