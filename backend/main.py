"""1989SHACK GAIHP service API.

This module deliberately exposes only public, non-sensitive diagnostics until
an approved identity and data contract is implemented.
"""
from __future__ import annotations

import logging
import os

import psycopg
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

SERVICE_NAME = "1989shack-gaihp-api"
API_VERSION = "0.1.0"
DATABASE_CONNECT_TIMEOUT_SECONDS = 2
DATABASE_STATEMENT_TIMEOUT_MS = 2000
logger = logging.getLogger(__name__)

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
    """Verify PostgreSQL connectivity with a bounded, read-only query."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        return JSONResponse(
            status_code=503,
            content={
                "ready": False,
                "service": SERVICE_NAME,
                "reason": "database_not_configured",
            },
        )

    try:
        # Bound both connection establishment and query execution. The server-
        # side settings keep this probe read-only and prevent a stalled query
        # from holding a readiness worker indefinitely.
        with psycopg.connect(
            database_url,
            connect_timeout=DATABASE_CONNECT_TIMEOUT_SECONDS,
            options=(
                "-c default_transaction_read_only=on "
                f"-c statement_timeout={DATABASE_STATEMENT_TIMEOUT_MS}"
            ),
        ) as connection:
            row = connection.execute("SELECT 1").fetchone()
            if row != (1,):
                raise RuntimeError("Unexpected database probe result")
    except Exception as exc:
        # Never expose connection strings, hostnames, SQL errors, or credentials
        # in a public health response or application log.
        logger.warning("Database readiness probe failed (%s)", type(exc).__name__)
        return JSONResponse(
            status_code=503,
            content={
                "ready": False,
                "service": SERVICE_NAME,
                "reason": "database_unavailable",
                "error_type": type(exc).__name__,
            },
        )

    return JSONResponse(
        status_code=200,
        content={"ready": True, "service": SERVICE_NAME},
    )


@app.get("/ready", tags=["diagnostics"])
def readiness() -> JSONResponse:
    return readiness_response()


@app.get("/api/v1/ready", tags=["diagnostics"])
def api_readiness() -> JSONResponse:
    return readiness_response()
