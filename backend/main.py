"""1989SHACK GAIHP service API.

This module deliberately exposes only public, non-sensitive diagnostics until
an approved identity and data contract is implemented.
"""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

SERVICE_NAME = "1989shack-gaihp-api"
API_VERSION = "0.1.0"

app = FastAPI(
    title="1989SHACK GAIHP API",
    version=API_VERSION,
    description="Versioned service boundary for the GAIHP platform.",
)

# CORS is disabled by default. Configure an explicit comma-separated origin
# allowlist in the hosting provider; never use a wildcard for credentialed APIs.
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
        allow_methods=["GET", "HEAD", "OPTIONS"],
        allow_headers=["Accept", "Content-Type"],
    )


def health_payload() -> dict[str, object]:
    return {"ok": True, "service": SERVICE_NAME, "version": API_VERSION}


@app.get("/", tags=["diagnostics"])
def home() -> dict[str, object]:
    return {
        "status": "live",
        "site": "1989shack.com",
        "platform": "GAIHP",
        "service": SERVICE_NAME,
        "api_version": API_VERSION,
    }


@app.get("/health", tags=["diagnostics"])
def health() -> dict[str, bool]:
    """Liveness check: confirms that the process can serve requests."""
    return {"ok": True}


@app.get("/api/v1/health", tags=["diagnostics"])
def api_health() -> dict[str, object]:
    return health_payload()


@app.get("/api/v1/version", tags=["diagnostics"])
def version() -> dict[str, str]:
    return {
        "service": SERVICE_NAME,
        "api_version": API_VERSION,
        "release": os.getenv("GAIHP_RELEASE", "unreleased"),
    }


def readiness_response() -> JSONResponse:
    """Readiness fails closed until a verified database adapter exists."""
    if not os.getenv("DATABASE_URL"):
        reason = "DATABASE_URL is not configured; data-backed features are disabled."
    else:
        # A configured URL is not proof of connectivity. Do not report ready
        # until an approved adapter can execute a real, bounded health query.
        reason = "Database connectivity probe is not implemented yet."
    return JSONResponse(
        status_code=503,
        content={"ready": False, "service": SERVICE_NAME, "reason": reason},
    )


@app.get("/ready", tags=["diagnostics"])
def readiness() -> JSONResponse:
    return readiness_response()


@app.get("/api/v1/ready", tags=["diagnostics"])
def api_readiness() -> JSONResponse:
    return readiness_response()
