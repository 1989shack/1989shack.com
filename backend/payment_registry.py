"""Read-only readiness registry for GAIHP's Liberian merchant payment stack.

This module intentionally does not create, capture, refund, route, or settle
payments. Provider adapters remain disabled until contracts, merchant onboarding,
credentials, webhooks, and end-to-end certification are complete.
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1/payments", tags=["payments"])

# Payment rails are the entities that actually authorize/collect customer funds.
RAILS: tuple[dict[str, Any], ...] = (
    {
        "id": "mtn_momo",
        "name": "MTN Mobile Money Liberia",
        "kind": "payment_rail",
        "currencies": ["LRD", "USD"],
        "merchant_direct_settlement": True,
        "custody_by_gaihp": False,
        "required_env": [
            "GAIHP_MTN_MOMO_API_BASE_URL",
            "GAIHP_MTN_MOMO_SUBSCRIPTION_KEY",
            "GAIHP_MTN_MOMO_API_USER",
            "GAIHP_MTN_MOMO_API_KEY",
        ],
        "enable_flag": "GAIHP_MTN_MOMO_ENABLED",
        "evidence": "Official Liberia collections and disbursements API exists; commercial partner onboarding required.",
    },
    {
        "id": "orange_money",
        "name": "Orange Money Liberia",
        "kind": "payment_rail",
        "currencies": ["LRD", "USD"],
        "merchant_direct_settlement": True,
        "custody_by_gaihp": False,
        "required_env": [
            "GAIHP_ORANGE_MONEY_API_BASE_URL",
            "GAIHP_ORANGE_MONEY_MERCHANT_ID",
            "GAIHP_ORANGE_MONEY_CLIENT_ID",
            "GAIHP_ORANGE_MONEY_CLIENT_SECRET",
        ],
        "enable_flag": "GAIHP_ORANGE_MONEY_ENABLED",
        "evidence": "Orange documents Liberia web payments; merchant/KYA and local operator approval required.",
    },
    {
        "id": "stripe",
        "name": "Stripe",
        "kind": "payment_rail",
        "currencies": ["USD"],
        "merchant_direct_settlement": True,
        "custody_by_gaihp": False,
        "required_env": [
            "GAIHP_STRIPE_SECRET_KEY",
            "GAIHP_STRIPE_WEBHOOK_SECRET",
        ],
        "enable_flag": "GAIHP_STRIPE_ENABLED",
        "evidence": "Restricted to eligible platform-owned transactions unless Stripe approves a compliant Connect model for each merchant and destination.",
    },
)

# Commerce systems are checkout channels, not payment processors.
CHANNELS: tuple[dict[str, Any], ...] = (
    {
        "id": "shopify",
        "name": "Shopify",
        "kind": "commerce_channel",
        "required_env": [
            "GAIHP_SHOPIFY_CLIENT_ID",
            "GAIHP_SHOPIFY_CLIENT_SECRET",
            "GAIHP_SHOPIFY_WEBHOOK_SECRET",
        ],
        "enable_flag": "GAIHP_SHOPIFY_CONNECTOR_ENABLED",
        "evidence": "Store is connected for inspection; a payment-provider/Payments App approval and store eligibility are separate requirements.",
    },
    {
        "id": "woocommerce",
        "name": "WooCommerce",
        "kind": "commerce_channel",
        "required_env": [
            "GAIHP_WOOCOMMERCE_WEBHOOK_SECRET",
        ],
        "enable_flag": "GAIHP_WOOCOMMERCE_CONNECTOR_ENABLED",
        "evidence": "No WordPress site is currently connected; installable gateway plugin and site-level authorization are required.",
    },
)


def _is_enabled(item: dict[str, Any]) -> bool:
    if os.getenv("GAIHP_PAYMENTS_ENABLED", "").strip().lower() != "true":
        return False
    if os.getenv(item["enable_flag"], "").strip().lower() != "true":
        return False
    return all(os.getenv(name, "").strip() for name in item["required_env"])


def _public_item(item: dict[str, Any]) -> dict[str, Any]:
    enabled = _is_enabled(item)
    required_present = all(os.getenv(name, "").strip() for name in item["required_env"])
    if enabled:
        status = "configured_pending_certification"
    elif not required_present:
        status = "credentials_or_onboarding_pending"
    else:
        status = "disabled_by_default"
    return {
        "id": item["id"],
        "name": item["name"],
        "kind": item["kind"],
        "status": status,
        "enabled": enabled,
        "merchant_direct_settlement": item.get("merchant_direct_settlement", True),
        "custody_by_gaihp": False,
        "currencies": item.get("currencies", []),
        "evidence": item["evidence"],
    }


def payment_capabilities() -> dict[str, Any]:
    rails = [_public_item(item) for item in RAILS]
    channels = [_public_item(item) for item in CHANNELS]
    return {
        "platform": "GAIHP",
        "mode": "software_orchestration_only",
        "merchant_funds_custody": False,
        "merchant_settlement": "direct_from_licensed_provider_to_merchant",
        "live_payments_enabled": False,
        "rails": rails,
        "channels": channels,
        "guardrails": [
            "GAIHP does not receive, hold, pool, split, or disburse merchant funds.",
            "A merchant must be approved by its payment provider and settle directly with that provider.",
            "No automatic provider failover after an ambiguous payment result.",
            "A payment is successful only after provider-authenticated server-side confirmation.",
            "Shopify and WooCommerce are checkout channels, not payment rails.",
            "Provider flags do not enable live payments until the implementation adds certified adapters and verified merchant authorization.",
        ],
    }


@router.get("/capabilities")
async def capabilities() -> dict[str, Any]:
    """Expose non-secret integration status; never exposes credential values."""
    return payment_capabilities()


@router.get("/readiness")
async def readiness() -> dict[str, Any]:
    snapshot = payment_capabilities()
    return {
        "ready_for_live_payments": False,
        "mode": snapshot["mode"],
        "merchant_funds_custody": False,
        "configured_rails": [item["id"] for item in snapshot["rails"] if item["enabled"]],
        "configured_channels": [item["id"] for item in snapshot["channels"] if item["enabled"]],
        "next_gate": "provider_contracts_credentials_merchant_onboarding_and_certification",
    }
