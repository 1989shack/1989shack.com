"""1989SHACK GAIHP origin-core API.

Public catalog and health are anonymous/read-only. Firebase ID tokens are
forwarded to Supabase Data API, where third-party trust and RLS validate them.
Business operations are narrowly scoped to caller-owned projects and support
tickets. No service-role key or privileged database credential is used.
"""
from __future__ import annotations

import base64
import json
import os
import time
from typing import Any, Literal

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from google_pay_tlm import is_configured as google_pay_is_configured, router as google_pay_router

SERVICE_NAME = "1989shack-gaihp-api"
API_VERSION = "0.4.0"
IDENTITY_TOKEN_VERIFIED = False

app = FastAPI(
    title="1989SHACK GAIHP Origin Core API",
    version=API_VERSION,
    description=(
        "GAIHP platform catalog, Firebase identity context, caller-scoped "
        "business operations and protected control-plane access checks."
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
        allow_methods=["GET", "POST", "PATCH", "HEAD", "OPTIONS"],
        allow_headers=["Accept", "Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class SupportTicketCreate(BaseModel):
    subject: str = Field(min_length=3, max_length=180)
    initial_message: str = Field(min_length=5, max_length=10000)


def supabase_config() -> tuple[str, str] | None:
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if not url or not key:
        return None
    return url, key


class MarketplaceProjectCreate(BaseModel):
    title: str = Field(min_length=5, max_length=120)
    category: str = Field(min_length=2, max_length=60)
    project_type: str = Field(min_length=2, max_length=40)
    description: str = Field(min_length=20, max_length=3000)
    location: str = Field(min_length=2, max_length=120)
    budget: float = Field(gt=0, le=100000000)
    currency: Literal["USD", "LRD"] = "USD"
    start_date: str | None = Field(default=None, max_length=10)
    duration: str = Field(min_length=2, max_length=60)
    required_skills: list[str] = Field(default_factory=list, max_length=20)
    requirements: str | None = Field(default=None, max_length=2000)


class BuilderProfileUpsert(BaseModel):
    account_type: Literal["builder", "client"]
    display_name: str = Field(min_length=2, max_length=100)
    bio: str | None = Field(default=None, max_length=1200)
    location: str | None = Field(default=None, max_length=120)
    skills: list[str] = Field(default_factory=list, max_length=30)
    portfolio_url: str | None = Field(default=None, max_length=500)
    avatar_url: str | None = Field(default=None, max_length=500)
    is_public: bool = True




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


async def supabase_post(
    path: str,
    *,
    headers: dict[str, str],
    params: dict[str, str] | None = None,
    payload: dict[str, Any],
) -> httpx.Response:
    config = supabase_config()
    if not config:
        raise RuntimeError("Supabase Data API is not configured.")
    base_url, _ = config
    async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0)) as client:
        return await client.post(
            f"{base_url}{path}",
            headers=headers,
            params=params,
            json=payload,
        )


async def supabase_patch(path: str, *, headers: dict[str, str], params: dict[str, str] | None = None, payload: dict[str, Any]) -> httpx.Response:
    config = supabase_config()
    if not config:
        raise RuntimeError("Supabase Data API is not configured.")
    base_url, _ = config
    async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0)) as client:
        return await client.patch(f"{base_url}{path}", headers=headers, params=params, json=payload)




def firebase_uid_from_token(authorization: str | None) -> str:
    """Extract a candidate UID; Supabase cryptographically validates the token.

    This decode is deliberately NOT treated as authentication. The token is
    forwarded unchanged to Supabase and the database RLS policy must validate
    its signature, issuer, audience, role and UID before any write can succeed.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="A Firebase ID token is required.")
    token = authorization.split(" ", 1)[1].strip()
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="A valid Firebase ID token is required.")
    try:
        payload_segment = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload_segment.encode("ascii")))
    except (ValueError, UnicodeError, json.JSONDecodeError):
        raise HTTPException(status_code=401, detail="A valid Firebase ID token is required.")
    project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip()
    uid = claims.get("sub") if isinstance(claims, dict) else None
    issuer = claims.get("iss") if isinstance(claims, dict) else None
    audience = claims.get("aud") if isinstance(claims, dict) else None
    expiry = claims.get("exp") if isinstance(claims, dict) else None
    if (
        not project_id
        or not isinstance(uid, str)
        or not 1 <= len(uid) <= 128
        or issuer != f"https://securetoken.google.com/{project_id}"
        or audience != project_id
        or not isinstance(expiry, (int, float))
        or expiry <= time.time()
    ):
        raise HTTPException(status_code=401, detail="Firebase token claims are invalid.")
    return uid


def authenticated_headers(authorization: str | None) -> dict[str, str]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="A Firebase ID token is required.")
    config = supabase_config()
    if not config or not os.getenv("FIREBASE_PROJECT_ID", "").strip():
        raise HTTPException(status_code=503, detail="Identity integration is not configured.")
    _, publishable_key = config
    return {
        "apikey": publishable_key,
        "Authorization": authorization,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def platform_catalog() -> dict[str, Any]:
    """Return public-safe component state without environment values or secrets."""
    config = supabase_config()
    firebase_project_configured = bool(os.getenv("FIREBASE_PROJECT_ID", "").strip())
    google_pay_configured = google_pay_is_configured()
    public_origin = os.getenv("GAIHP_PUBLIC_ORIGIN", "").strip().rstrip("/")
    return {
        "platform": "GAIHP",
        "full_name": "Global Architecture Infrastructure Hosting Platform",
        "service": SERVICE_NAME,
        "api_version": API_VERSION,
        "environment": os.getenv("GAIHP_ENVIRONMENT", "unconfigured"),
        "public_origin": public_origin or None,
        "components": [
            {"id": "origin_api", "name": "Origin Core API", "role": "Versioned platform API and public diagnostics", "status": "operational"},
            {"id": "public_web", "name": "Public web origin", "role": "1989shack.com React experience", "status": "origin_configured" if public_origin else "not_configured"},
            {"id": "database", "name": "Supabase PostgreSQL", "role": "Platform persistence and row-level authorization", "status": "data_api_configured_probe_pending" if config else "not_configured"},
            {"id": "identity", "name": "Firebase Authentication", "role": "Authoritative identity provider; validated by Supabase third-party trust", "status": "project_configured_verification_pending" if firebase_project_configured else "not_configured"},
            {"id": "control_plane", "name": "GAIHP Control Plane", "role": "Protected administration, policy and audit", "status": "access_check_available_mutations_disabled"},
            {"id": "google_pay_tlm", "name": "Google Pay Token Lifecycle", "role": "Verified merchant token lifecycle notifications", "status": "configured" if google_pay_configured else "disabled_pending_database_and_credentials"},
            {"id": "business_operations", "name": "Caller-scoped business operations", "role": "Owner-scoped projects and customer support tickets", "status": "rls_guarded_api_available" if config and firebase_project_configured else "not_configured"},
            {"id": "orchestration", "name": "Service orchestration", "role": "Service lifecycle, health supervision and recovery", "status": "monitoring_and_lifecycle_setup_pending"},
        ],
        "capabilities": {
            "public_catalog": True,
            "liveness": True,
            "supabase_data_api_probe": bool(config),
            "firebase_session_validation_via_supabase": bool(config and firebase_project_configured),
            "authenticated_identity_context": True,
            "control_plane_access_check": True,
            "google_pay_token_lifecycle_notifications": google_pay_configured,
            "control_plane_mutations": False,
            "business_data_operations": bool(config and firebase_project_configured),
            "service_orchestration": False,
            "caller_scoped_projects": True,
            "caller_scoped_support_tickets": True,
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
    headers = authenticated_headers(authorization)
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
        raise HTTPException(status_code=401, detail="Firebase session was not accepted by Supabase.")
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


def ensure_supabase_success(response: httpx.Response, *, operation: str) -> Any:
    if response.status_code in (401, 403):
        status = 401 if response.status_code == 401 else 403
        raise HTTPException(status_code=status, detail=f"Supabase rejected the {operation}; verify Firebase trust and RLS permissions.")
    if response.status_code == 404:
        raise HTTPException(status_code=503, detail="BuilderHub marketplace schema is not installed in this environment.")
    if response.status_code >= 500:
        raise HTTPException(status_code=503, detail=f"Supabase is unavailable for the {operation}.")
    if response.status_code not in (200, 201, 204):
        raise HTTPException(status_code=422, detail=f"The {operation} was rejected by data validation or row-level security.")
    try:
        return response.json() if response.status_code != 204 else None
    except ValueError:
        raise HTTPException(status_code=503, detail="Supabase returned an invalid response.")


@app.get("/", tags=["diagnostics"])
def home() -> dict[str, Any]:
    return {"status": "live", "platform": "GAIHP", "service": SERVICE_NAME, "api_version": API_VERSION, "catalog": "/api/v1/platform", "health": "/api/v1/health", "readiness": "/api/v1/ready"}


@app.get("/health", tags=["diagnostics"])
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/v1/health", tags=["diagnostics"])
def api_health() -> dict[str, Any]:
    return {"ok": True, "service": SERVICE_NAME, "version": API_VERSION}


@app.get("/api/v1/version", tags=["diagnostics"])
def version() -> dict[str, str]:
    return {"service": SERVICE_NAME, "api_version": API_VERSION, "release": os.getenv("GAIHP_RELEASE", "unreleased")}


@app.get("/api/v1/platform", tags=["platform"])
async def platform() -> dict[str, Any]:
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
    return {"platform": catalog["platform"], "api_version": catalog["api_version"], "services": catalog["components"]}


@app.get("/api/v1/identity/me", tags=["identity"])
async def identity_me(authorization: str | None = Header(default=None, alias="Authorization")) -> dict[str, Any]:
    return await user_context_from_token(authorization)


@app.get("/api/v1/projects", tags=["business-operations"])
async def list_projects(authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    headers = authenticated_headers(authorization)
    try:
        response = await supabase_get(
            "/rest/v1/client_projects",
            headers=headers,
            params={"select": "id,name,description,status,created_at,updated_at", "order": "created_at.desc", "limit": "100"},
        )
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Project data is unavailable.")
    return ensure_supabase_success(response, operation="project read")


@app.post("/api/v1/projects", status_code=201, tags=["business-operations"])
async def create_project(payload: ProjectCreate, authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    uid = firebase_uid_from_token(authorization)
    headers = authenticated_headers(authorization)
    headers["Prefer"] = "return=representation"
    try:
        response = await supabase_post(
            "/rest/v1/client_projects",
            headers=headers,
            params={"select": "id,name,description,status,created_at,updated_at"},
            payload={"owner_firebase_uid": uid, "name": payload.name.strip(), "description": payload.description},
        )
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Project data is unavailable.")
    return ensure_supabase_success(response, operation="project creation")


@app.get("/api/v1/support/tickets", tags=["business-operations"])
async def list_support_tickets(authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    headers = authenticated_headers(authorization)
    try:
        response = await supabase_get(
            "/rest/v1/support_tickets",
            headers=headers,
            params={"select": "id,subject,status,priority,created_at,updated_at", "order": "created_at.desc", "limit": "100"},
        )
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Support data is unavailable.")
    return ensure_supabase_success(response, operation="support ticket read")


@app.post("/api/v1/support/tickets", status_code=201, tags=["business-operations"])
async def create_support_ticket(payload: SupportTicketCreate, authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    uid = firebase_uid_from_token(authorization)
    headers = authenticated_headers(authorization)
    headers["Prefer"] = "return=representation"
    try:
        response = await supabase_post(
            "/rest/v1/support_tickets",
            headers=headers,
            params={"select": "id,subject,status,priority,created_at,updated_at"},
            payload={
                "customer_firebase_uid": uid,
                "subject": payload.subject.strip(),
                "initial_message": payload.initial_message.strip(),
                "status": "open",
                "priority": "normal",
                "assigned_to_firebase_uid": None,
            },
        )
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Support data is unavailable.")
    return ensure_supabase_success(response, operation="support ticket creation")


@app.get("/api/v1/control-plane/access", tags=["control-plane"])
async def control_plane_access(authorization: str | None = Header(default=None, alias="Authorization")) -> dict[str, Any]:
    context = await user_context_from_token(authorization)
    required_roles = ["admin", "platform_operator"]
    allowed = any(role in required_roles for role in context["roles"])
    return {"allowed": allowed, "required_roles": required_roles, "roles": context["roles"], "mutations_enabled": False}


async def readiness_response() -> JSONResponse:
    database = await database_probe()
    identity_configured = bool(supabase_config() and os.getenv("FIREBASE_PROJECT_ID", "").strip())
    identity = {
        "status": "verified" if IDENTITY_TOKEN_VERIFIED else "awaiting_valid_firebase_session" if identity_configured else "not_configured",
        "ok": IDENTITY_TOKEN_VERIFIED,
        "provider": "firebase_via_supabase_third_party_auth",
    }
    ready = database["ok"] and identity["ok"]
    body = {
        "ready": ready,
        "service": SERVICE_NAME,
        "dependencies": {"database": database, "identity": identity},
        "disabled_capabilities": ["control_plane_mutations", "service_orchestration"],
    }
    return JSONResponse(status_code=200 if ready else 503, content=body)


@app.get("/api/v1/marketplace/projects", tags=["marketplace"])
async def marketplace_projects() -> Any:
    """Public directory: only rows published by the marketplace policy are visible."""
    config = supabase_config()
    if not config:
        raise HTTPException(status_code=503, detail="Marketplace data is not configured.")
    _, publishable_key = config
    try:
        response = await supabase_get(
            "/rest/v1/builderhub_projects",
            headers={"apikey": publishable_key, "Accept": "application/json"},
            params={"select": "id,title,category,project_type,description,location,budget,currency,start_date,duration,required_skills,requirements,status,created_at", "status": "eq.published", "order": "created_at.desc", "limit": "100"},
        )
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Marketplace projects are unavailable.")
    return ensure_supabase_success(response, operation="public marketplace read")


@app.get("/api/v1/marketplace/projects/{project_id}", tags=["marketplace"])
async def marketplace_project_detail(project_id: str) -> Any:
    config = supabase_config()
    if not config:
        raise HTTPException(status_code=503, detail="Marketplace data is not configured.")
    _, publishable_key = config
    try:
        response = await supabase_get(
            "/rest/v1/builderhub_projects",
            headers={"apikey": publishable_key, "Accept": "application/json"},
            params={"select": "id,title,category,project_type,description,location,budget,currency,start_date,duration,required_skills,requirements,status,created_at", "id": f"eq.{project_id}", "status": "eq.published", "limit": "1"},
        )
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Marketplace project is unavailable.")
    rows = ensure_supabase_success(response, operation="marketplace project read")
    if not isinstance(rows, list) or not rows:
        raise HTTPException(status_code=404, detail="Published project not found.")
    return {key: rows[0][key] for key in ("id", "title", "category", "project_type", "description", "location", "budget", "currency", "start_date", "duration", "required_skills", "requirements", "status", "created_at") if key in rows[0]}


@app.post("/api/v1/marketplace/projects", status_code=201, tags=["marketplace"])
async def marketplace_create_project(payload: MarketplaceProjectCreate, authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    await user_context_from_token(authorization)
    uid = firebase_uid_from_token(authorization)
    headers = authenticated_headers(authorization)
    headers["Prefer"] = "return=representation"
    body = payload.model_dump()
    body.update({"owner_firebase_uid": uid})
    try:
        response = await supabase_post("/rest/v1/builderhub_projects", headers=headers, params={"select": "id,title,status,created_at"}, payload=body)
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Project publishing is unavailable.")
    return ensure_supabase_success(response, operation="marketplace project creation")


@app.get("/api/v1/marketplace/me/projects", tags=["marketplace"])
async def marketplace_my_projects(authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    await user_context_from_token(authorization)
    uid = firebase_uid_from_token(authorization)
    headers = authenticated_headers(authorization)
    try:
        response = await supabase_get("/rest/v1/builderhub_projects", headers=headers, params={"select": "id,title,category,location,budget,currency,status,created_at", "owner_firebase_uid": f"eq.{uid}", "order": "created_at.desc", "limit": "100"})
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Your projects are unavailable.")
    return ensure_supabase_success(response, operation="owner project read")


@app.get("/api/v1/marketplace/builders", tags=["marketplace"])
async def marketplace_builders() -> Any:
    config = supabase_config()
    if not config:
        raise HTTPException(status_code=503, detail="Marketplace data is not configured.")
    _, publishable_key = config
    try:
        response = await supabase_get("/rest/v1/builderhub_profiles", headers={"apikey": publishable_key, "Accept": "application/json"}, params={"select": "id,display_name,bio,location,skills,portfolio_url,avatar_url,updated_at", "account_type": "eq.builder", "is_public": "eq.true", "order": "updated_at.desc", "limit": "100"})
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Builder directory is unavailable.")
    return ensure_supabase_success(response, operation="public builder directory read")


@app.get("/api/v1/marketplace/builders/{profile_id}", tags=["marketplace"])
async def marketplace_builder_detail(profile_id: str) -> Any:
    config = supabase_config()
    if not config:
        raise HTTPException(status_code=503, detail="Marketplace data is not configured.")
    _, publishable_key = config
    try:
        response = await supabase_get("/rest/v1/builderhub_profiles", headers={"apikey": publishable_key, "Accept": "application/json"}, params={"select": "id,display_name,bio,location,skills,portfolio_url,avatar_url,updated_at", "id": f"eq.{profile_id}", "account_type": "eq.builder", "is_public": "eq.true", "limit": "1"})
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Builder profile is unavailable.")
    rows = ensure_supabase_success(response, operation="public builder profile read")
    if not isinstance(rows, list) or not rows:
        raise HTTPException(status_code=404, detail="Public builder profile not found.")
    return {key: rows[0][key] for key in ("id", "display_name", "bio", "location", "skills", "portfolio_url", "avatar_url", "updated_at") if key in rows[0]}


@app.post("/api/v1/marketplace/profile", status_code=200, tags=["marketplace"])
async def marketplace_upsert_profile(payload: BuilderProfileUpsert, authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    await user_context_from_token(authorization)
    uid = firebase_uid_from_token(authorization)
    headers = authenticated_headers(authorization)
    headers["Prefer"] = "resolution=merge-duplicates,return=representation"
    body = payload.model_dump()
    body.update({"firebase_uid": uid})
    try:
        response = await supabase_post("/rest/v1/builderhub_profiles", headers=headers, params={"on_conflict": "firebase_uid", "select": "id,account_type,display_name,is_public,updated_at"}, payload=body)
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Profile saving is unavailable.")
    return ensure_supabase_success(response, operation="profile save")


@app.get("/api/v1/marketplace/me/profile", tags=["marketplace"])
async def marketplace_my_profile(authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    await user_context_from_token(authorization)
    uid = firebase_uid_from_token(authorization)
    headers = authenticated_headers(authorization)
    try:
        response = await supabase_get(
            "/rest/v1/builderhub_profiles",
            headers=headers,
            params={
                "select": "id,account_type,display_name,bio,location,skills,portfolio_url,avatar_url,is_public,updated_at",
                "firebase_uid": f"eq.{uid}",
                "limit": "1",
            },
        )
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Your profile is unavailable.")
    rows = ensure_supabase_success(response, operation="owner profile read")
    return rows[0] if isinstance(rows, list) and rows else None


@app.get("/api/v1/marketplace/admin/projects", tags=["marketplace"])
async def marketplace_admin_projects(authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    context = await user_context_from_token(authorization)
    if not any(role in ("admin", "platform_operator") for role in context["roles"]):
        raise HTTPException(status_code=403, detail="Marketplace moderation requires an assigned administrator role.")
    headers = authenticated_headers(authorization)
    try:
        response = await supabase_get(
            "/rest/v1/builderhub_projects",
            headers=headers,
            params={
                "select": "id,title,category,project_type,description,location,budget,currency,duration,start_date,required_skills,status,created_at",
                "order": "created_at.desc",
                "limit": "200",
            },
        )
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Marketplace moderation data is unavailable.")
    return ensure_supabase_success(response, operation="marketplace moderation read")


@app.patch("/api/v1/marketplace/projects/{project_id}/status", tags=["marketplace"])
async def marketplace_moderate_project(project_id: str, status: Literal["published", "closed", "removed"], authorization: str | None = Header(default=None, alias="Authorization")) -> Any:
    context = await user_context_from_token(authorization)
    if not any(role in ("admin", "platform_operator") for role in context["roles"]):
        raise HTTPException(status_code=403, detail="Marketplace moderation requires an assigned administrator role.")
    headers = authenticated_headers(authorization)
    headers["Prefer"] = "return=representation"
    try:
        response = await supabase_patch("/rest/v1/builderhub_projects", headers=headers, params={"id": f"eq.{project_id}", "select": "id,title,status,updated_at"}, payload={"status": status})
    except (httpx.RequestError, RuntimeError):
        raise HTTPException(status_code=503, detail="Marketplace moderation is unavailable.")
    rows = ensure_supabase_success(response, operation="marketplace moderation")
    if not isinstance(rows, list) or not rows:
        raise HTTPException(status_code=404, detail="Project not found or not accessible.")
    return rows[0]


@app.get("/ready", tags=["diagnostics"])
async def readiness() -> JSONResponse:
    return await readiness_response()


@app.get("/api/v1/ready", tags=["diagnostics"])
async def api_readiness() -> JSONResponse:
    return await readiness_response()
