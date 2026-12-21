"""Stripe webhook authentication and effects."""

import hashlib
import hmac
import json
import os
import time

from sqlalchemy import select

from app.core.config import settings
from app.models.order import Order, OrderStatus
from app.models.user import User
from app.routes.webhooks import verify_stripe_signature

SECRET = os.environ["STRIPE_WEBHOOK_SECRET"]


def _sign(payload: bytes, secret: str = SECRET, timestamp: int | None = None) -> str:
    stamp = int(time.time()) if timestamp is None else timestamp
    digest = hmac.new(secret.encode(), f"{stamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={digest}"


def _event(event_type: str, obj: dict) -> bytes:
    return json.dumps({"type": event_type, "data": {"object": obj}}).encode()


def test_signature_accepts_only_a_fresh_matching_digest():
    payload = b'{"type":"x"}'
    assert verify_stripe_signature(payload, _sign(payload), SECRET)
    assert not verify_stripe_signature(payload + b" ", _sign(payload), SECRET)
    assert not verify_stripe_signature(payload, _sign(payload, secret="other"), SECRET)
    assert not verify_stripe_signature(payload, _sign(payload, timestamp=1), SECRET)
    assert not verify_stripe_signature(payload, "", SECRET)
    assert not verify_stripe_signature(payload, "v1=abc", SECRET)
    assert not verify_stripe_signature(payload, "t=notanumber,v1=abc", SECRET)
    assert not verify_stripe_signature(payload, _sign(payload, secret=""), "")


async def test_unsigned_event_cannot_mark_an_order_paid(client, product, auth_headers, db):
    headers, user = auth_headers
    await client.post("/orders", json={"items": [{"product_id": str(product.id)}]}, headers=headers)
    order = (await db.execute(select(Order))).scalar_one()
    order.stripe_payment_intent_id = "pi_123"
    await db.commit()

    payload = _event("payment_intent.succeeded", {"id": "pi_123"})
    unsigned = await client.post("/webhooks/stripe", content=payload)
    assert unsigned.status_code == 400
    forged = await client.post(
        "/webhooks/stripe",
        content=payload,
        headers={"stripe-signature": _sign(payload, secret="attacker")},
    )
    assert forged.status_code == 400
    await db.refresh(order)
    assert order.status == OrderStatus.pending

    signed = await client.post(
        "/webhooks/stripe", content=payload, headers={"stripe-signature": _sign(payload)}
    )
    assert signed.status_code == 200 and signed.json() == {"received": True}
    await db.refresh(order)
    assert order.status == OrderStatus.paid


async def test_subscription_update_sets_user_status(client, auth_headers, db):
    user = (await db.execute(select(User))).scalar_one()
    user.stripe_customer_id = "cus_1"
    await db.commit()
    payload = _event("customer.subscription.updated", {"customer": "cus_1", "status": "active"})
    response = await client.post(
        "/webhooks/stripe", content=payload, headers={"stripe-signature": _sign(payload)}
    )
    assert response.status_code == 200
    await db.refresh(user)
    assert user.subscription_status == "active"


async def test_signed_but_malformed_payload_is_rejected(client):
    payload = b"not json"
    response = await client.post(
        "/webhooks/stripe", content=payload, headers={"stripe-signature": _sign(payload)}
    )
    assert response.status_code == 400


async def test_webhook_fails_closed_without_a_signing_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "stripe_webhook_secret", "")
    payload = _event("payment_intent.succeeded", {"id": "pi_x"})
    response = await client.post(
        "/webhooks/stripe", content=payload, headers={"stripe-signature": _sign(payload)}
    )
    assert response.status_code == 503
