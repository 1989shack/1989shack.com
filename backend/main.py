"""1989SHACK GAIHP origin-core API.

Public catalog and health are anonymous/read-only. Identity context is resolved
by forwarding Firebase ID tokens to Supabase Data API, where the configured
Firebase third-party trust and row-level security policies validate the token.
No service-role key or privileged database credential is used.
"""
from __future__ import annotations

import os
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

SERVICE_NAME = "1989shack-gaihp-api"
API_VERSION = "0.3.0"
IDENTITY_TOKEN_VERIFIED = False

app = FastAPI(
    title="1989SHACK GAIHP Origin Core API",
    version=API_VERSION,
    description=(
        "GAIHP platform catalog, Supabase Data API readiness and Firebase "
        "identity context. Administrative mutations remain disabled."
    ),
    docs_url="/api/docs",
    redoc_url=None,
)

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
        allow_headers=["Accept", "Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )


def supabase_config() -> tuple[str, str] | None:
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if not url or not key:
        return None
    return url, key


async def supabase_get(
    path: str,
    *,
    headers: dict[str, str],
    params: dict[str, str] | None = None,
) -> httpx.Response:
    config = supabase_config()
    if not config:
        raise RuntimeError("Supabase Data API is not configured.")
    base_url, _ = config
    async with httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=2.0)) as client:
        return await client.get(f"{base_url}{path}", headers=headers, params=params)


def platform_catalog() -> dict[str, Any]:
    """Return public-safe component state without environment values or secrets."""
    config = supabase_config()
    firebase_project_configured = bool(os.getenv("FIREBASE_PROJECT_ID", "").strip())
    public_origin = os.getenv("GAIHP_PUBLIC_ORIGIN", "").strip().rstrip("/")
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
                "status": "data_api_configured_probe_pending" if config else "not_configured",
            },
            {
                "id": "identity",
                "name": "Firebase Authentication",
                "role": "Authoritative identity provider; validated by Supabase third-party trust",
                "status": (
                    "project_configured_verification_pending"
                    if firebase_project_configured
                    else "not_configured"
                ),
            },
            {
                "id": "control_plane",
                "name": "GAIHP Control Plane",
                "role": "Protected administration, policy and audit",
                "status": "access_check_available_mutations_disabled",
            },
        ],
        "capabilities": {
            "public_catalog": True,
            "liveness": True,
            "supabase_data_api_probe": bool(config),
            "firebase_session_validation_via_supabase": bool(config and firebase_project_configured),
            "authenticated_identity_context": True,
            "control_plane_access_check": True,
            "control_plane_mutations": False,
            "business_data_operations": False,
            "service_orchestration": False,
        },
    }


async def database_probe() -> dict[str, Any]:
    """Check the Supabase Data API with a bounded, public-read-only query."""
    config = supabase_config()
    if not config:
        return {"status": "not_configured", "ok": False}
    _, publishable_key = config
    try:
        response = await supabase_get(
            "/rest/v1/service_catalog",
            headers={"apikey": publishable_key, "Accept": "application/json"},
            params={"select": "id", "limit": "1"},
        )
        if response.status_code == 200 and isinstance(response.json(), list):
            return {"status": "connected", "ok": True}
        if response.status_code in (401, 403):
            return {"status": "unauthorized_or_not_exposed", "ok": False}
        return {"status": "unavailable", "ok": False}
    except (httpx.RequestError, ValueError, RuntimeError):
        return {"status": "unavailable", "ok": False}


async def user_context_from_token(authorization: str | None) -> dict[str, Any]:
    """Let Supabase validate the Firebase token and enforce self-only RLS."""
    global IDENTITY_TOKEN_VERIFIED
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="A Firebase ID token is required.")

    config = supabase_config()
    if not config or not os.getenv("FIREBASE_PROJECT_ID", "").strip():
        raise HTTPException(status_code=503, detail="Identity integration is not configured.")

    _, publishable_key = config
    headers = {
        "apikey": publishable_key,
        "Authorization": authorization,
        "Accept": "application/json",
    }
    try:
        profile_response = await supabase_get(
            "/rest/v1/profiles",
            headers=headers,
            params={"select": "firebase_uid,email,display_name,avatar_url", "limit": "1"},
        )
        roles_response = await supabase_get(
            "/rest/v1/user_roles",
            headers=headers,
            params={"select": "role", "limit": "10"},
        )
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Identity provider is unavailable.")

    if profile_response.status_code in (401, 403) or roles_response.status_code in (401, 403):
        raise HTTPException(
            status_code=401,
            detail="Firebase session was not accepted by Supabase. Check the project trust and authenticated role claim.",
        )
    if profile_response.status_code != 200 or roles_response.status_code != 200:
        raise HTTPException(status_code=503, detail="Identity data could not be read.")

    try:
        profiles = profile_response.json()
        role_rows = roles_response.json()
    except ValueError:
        raise HTTPException(status_code=503, detail="Identity provider returned an invalid response.")
    if not isinstance(profiles, list) or not isinstance(role_rows, list):
        raise HTTPException(status_code=503, detail="Identity provider returned an invalid response.")

    IDENTITY_TOKEN_VERIFIED = True
    profile = profiles[0] if profiles else None
    roles = sorted({
        str(row.get("role"))
        for row in role_rows
        if isinstance(row, dict) and row.get("role")
    })
    return {
        "authenticated": True,
        "firebase_uid": profile.get("firebase_uid") if isinstance(profile, dict) else None,
        "profile": profile,
        "profile_provisioned": isinstance(profile, dict),
        "roles": roles,
    }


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
    return {"ok": True, "service": SERVICE_NAME, "version": API_VERSION}


@app.get("/api/v1/version", tags=["diagnostics"])
def version() -> dict[str, str]:
    return {
        "service": SERVICE_NAME,
        "api_version": API_VERSION,
        "release": os.getenv("GAIHP_RELEASE", "unreleased"),
    }


@app.get("/api/v1/platform", tags=["platform"])
async def platform() -> dict[str, Any]:
    """Live public-safe platform inventory with a bounded data API probe."""
    catalog = platform_catalog()
    database = await database_probe()
    for component in catalog["components"]:
        if component["id"] == "database":
            component["status"] = database["status"]
    catalog["dependencies"] = {"database": database}
    return catalog


@app.get("/api/v1/services", tags=["platform"])
async def services() -> dict[str, Any]:
    catalog = await platform()
    return {
        "platform": catalog["platform"],
        "api_version": catalog["api_version"],
        "services": catalog["components"],
    }


@app.get("/api/v1/identity/me", tags=["identity"])
async def identity_me(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Return only the caller's profile and roles under Supabase RLS."""
    return await user_context_from_token(authorization)


@app.get("/api/v1/control-plane/access", tags=["control-plane"])
async def control_plane_access(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Read-only operator access check; no privileged mutation is exposed."""
    context = await user_context_from_token(authorization)
    required_roles = ["admin", "platform_operator"]
    allowed = any(role in required_roles for role in context["roles"])
    return {
        "allowed": allowed,
        "required_roles": required_roles,
        "roles": context["roles"],
        "mutations_enabled": False,
    }


async def readiness_response() -> JSONResponse:
    """Ready only after data connectivity and a valid Firebase session are proven."""
    database = await database_probe()
    identity_configured = bool(
        supabase_config() and os.getenv("FIREBASE_PROJECT_ID", "").strip()
    )
    identity = {
        "status": (
            "verified"
            if IDENTITY_TOKEN_VERIFIED
            else "awaiting_valid_firebase_session"
            if identity_configured
            else "not_configured"
        ),
        "ok": IDENTITY_TOKEN_VERIFIED,
        "provider": "firebase_via_supabase_third_party_auth",
    }
    ready = database["ok"] and identity["ok"]
    body = {
        "ready": ready,
        "service": SERVICE_NAME,
        "dependencies": {"database": database, "identity": identity},
        "disabled_capabilities": [
            "control_plane_mutations",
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
