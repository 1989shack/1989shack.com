"""1989SHACK GAIHP origin-core API.

This service exposes public platform metadata and bounded dependency diagnostics.
Identity and administrative operations remain disabled until server-side Firebase
verification and the existing Supabase authorization model are integrated.
"""
from __future__ import annotations

import os
from typing import Any

import asyncpg
from fastapi import FastAPI
from google_pay_lifecycle import router as google_pay_router
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

SERVICE_NAME = "1989shack-gaihp-api"
API_VERSION = "0.3.0"

app = FastAPI(
    title="1989SHACK GAIHP Origin Core API",
    version=API_VERSION,
    description=(
        "GAIHP public service catalog and origin-core diagnostics. "
        "Protected control-plane and data operations are not enabled."
    ),
    docs_url="/api/docs",
    redoc_url=None,
)

app.include_router(google_pay_router)

allowed_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv("GAIHP_CORS_ORIGINS", "").split(",")
    if origin.strip()
]
if allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "HEAD", "OPTIONS", "POST"],
        allow_headers=["Accept", "Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )


def health_payload() -> dict[str, Any]:
    return {"ok": True, "service": SERVICE_NAME, "version": API_VERSION}


def platform_catalog() -> dict[str, Any]:
    """Return a public-safe inventory; never return environment values or secrets."""
    public_origin = os.getenv("GAIHP_PUBLIC_ORIGIN", "").strip().rstrip("/")
    database_configured = bool(os.getenv("DATABASE_URL"))
    firebase_project_configured = bool(os.getenv("FIREBASE_PROJECT_ID"))
    return {
        "platform": "GAIHP",
        "full_name": "Global Architecture Infrastructure Hosting Platform",
        "service": SERVICE_NAME,
        "api_version": API_VERSION,
        "environment": os.getenv("GAIHP_ENVIRONMENT", "unconfigured"),
        "public_origin": public_origin or None,
        "components": [
            {
                "id": "origin_api",
                "name": "Origin Core API",
                "role": "Versioned platform API and public diagnostics",
                "status": "operational",
            },
            {
                "id": "public_web",
                "name": "Public web origin",
                "role": "1989shack.com React experience",
                "status": "origin_configured" if public_origin else "not_configured",
            },
            {
                "id": "database",
                "name": "Supabase PostgreSQL",
                "role": "Platform persistence and row-level authorization",
                "status": "connection_configured" if database_configured else "not_configured",
            },
            {
                "id": "identity",
                "name": "Firebase Authentication",
                "role": "Authoritative identity provider",
                "status": (
                    "project_configured_verification_pending"
                    if firebase_project_configured
                    else "not_configured"
                ),
            },
            {
                "id": "google_pay_tlm",
                "name": "Google Pay token lifecycle receiver",
                "role": "Verified ECv2 token status notifications",
                "status": "configured" if os.getenv("GOOGLE_PAY_ENABLED", "").lower() == "true" else "disabled_pending_configuration",
            },
            {
                "id": "control_plane",
                "name": "GAIHP Control Plane",
                "role": "Protected administration, policy and audit",
                "status": "disabled_pending_identity_and_rbac",
            },
        ],
        "capabilities": {
            "public_catalog": True,
            "liveness": True,
            "database_readiness_probe": True,
            "google_pay_token_lifecycle_notifications": os.getenv("GOOGLE_PAY_ENABLED", "").lower() == "true",
            "firebase_token_verification": False,
            "authenticated_control_plane": False,
            "business_data_operations": False,
            "service_orchestration": False,
        },
    }


async def database_probe() -> dict[str, Any]:
    """Run a read-only, bounded PostgreSQL probe; never mutate the database."""
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        return {"status": "not_configured", "ok": False}
    connection = None
    try:
        connection = await asyncpg.connect(
            dsn=dsn,
            ssl="require",
            timeout=2.0,
            command_timeout=2.0,
            statement_cache_size=0,
        )
        result = await connection.fetchval("SELECT 1")
        if result != 1:
            return {"status": "probe_failed", "ok": False}
        return {"status": "connected", "ok": True}
    except Exception:
        # Deliberately omit exception text: driver errors can contain host or
        # connection details. Operators should inspect provider-side logs.
        return {"status": "unavailable", "ok": False}
    finally:
        if connection is not None:
            try:
                await connection.close()
            except Exception:
                pass


@app.get("/", tags=["diagnostics"])
def home() -> dict[str, Any]:
    return {
        "status": "live",
        "platform": "GAIHP",
        "service": SERVICE_NAME,
        "api_version": API_VERSION,
        "catalog": "/api/v1/platform",
        "health": "/api/v1/health",
        "readiness": "/api/v1/ready",
    }


@app.get("/health", tags=["diagnostics"])
def health() -> dict[str, bool]:
    """Liveness: confirms only that the process can serve requests."""
    return {"ok": True}


@app.get("/api/v1/health", tags=["diagnostics"])
def api_health() -> dict[str, Any]:
    return health_payload()


@app.get("/api/v1/version", tags=["diagnostics"])
def version() -> dict[str, str]:
    return {
        "service": SERVICE_NAME,
        "api_version": API_VERSION,
        "release": os.getenv("GAIHP_RELEASE", "unreleased"),
    }


@app.get("/api/v1/platform", tags=["platform"])
def platform() -> dict[str, Any]:
    """Public-safe platform identity and component inventory."""
    return platform_catalog()


@app.get("/api/v1/services", tags=["platform"])
def services() -> dict[str, Any]:
    """Machine-readable component catalog with explicit incomplete states."""
    catalog = platform_catalog()
    return {
        "platform": catalog["platform"],
        "api_version": catalog["api_version"],
        "services": catalog["components"],
    }


async def readiness_response() -> JSONResponse:
    """Readiness requires real data connectivity and identity implementation."""
    database = await database_probe()
    identity = {
        "status": "not_implemented",
        "ok": False,
        "provider": "firebase",
    }
    ready = database["ok"] and identity["ok"]
    body = {
        "ready": ready,
        "service": SERVICE_NAME,
        "dependencies": {
            "database": database,
            "identity": identity,
        },
        "disabled_capabilities": [
            "authenticated_control_plane",
            "business_data_operations",
            "service_orchestration",
        ],
    }
    return JSONResponse(status_code=200 if ready else 503, content=body)


@app.get("/ready", tags=["diagnostics"])
async def readiness() -> JSONResponse:
    return await readiness_response()


@app.get("/api/v1/ready", tags=["diagnostics"])
async def api_readiness() -> JSONResponse:
    return await readiness_response()


from google_pay_tlm import router as google_pay_router
app.include_router(google_pay_router)
