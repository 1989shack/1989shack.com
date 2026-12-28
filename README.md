# 1989shack.com
Web Hosting, Domains Registrars, DNS Records with WHOIS Protection and IP Servers addresses

> **1989SHACK — Parent AI Company**
> Parent: https://1989shack.com
> Child: https://joinbuilderhub.com — BuilderHub / Origin Core
> Backend: FastAPI Origin Core + Supabase Data API
> Frontend: React/Vite static origin on Render; custom domain pending
> Status: **Origin Core Phase 2 deployed; full GAIHP backbone and custom-domain cutover not complete**

## Verified runtime state — 2026-12-28

- Production React origin: https://one989shack-gaihp-production.onrender.com
- Production Origin Core API: https://one989shack-gaihp-api.onrender.com (API v0.3.0)
- The public React app reads its live service catalog from the Origin Core API.
- The API's read-only Supabase Data API probe is connected to the existing 1989SHACK project. Firebase session validation is wired through Supabase third-party authentication and existing RLS, but a real Firebase session has not yet passed end-to-end verification.
- No administrator or platform-operator role is currently assigned. Control-plane access checks are read-only; administrative mutations and business workflows remain disabled.
- The apex and www custom domains are not yet routed to this Render production origin. Do not describe the public custom-domain launch as complete.
- This deployment is a working origin-core foundation, not yet the complete global hosting backbone: service orchestration, operational control plane, backups/restore, centralized observability, failover, and production capacity acceptance remain outstanding.

## 🚀 What Is 1989SHACK?

1989SHACK is an AI Company from Liberia, built for the world.
- **Parent:** 1989shack.com — Appstore, Pay, Liberia Car Factory, Web Hosting
- **Child:** joinbuilderhub.com — BuilderHub, Origin Core, Jobs, Building
- **Hosting:** cPanel / WHM Automation — This repo installs cPanel + creates accounts automatically via GitHub Secrets


# 1989 SHACK Master Infrastructure & API Documentation
Version: 1.3 – Brotherhood Approved Proposed Revision
Project: 1989 Shack / BuilderHub / GAIHP
Primary API domain: api.1989shack.com
Application platform: Base44 + FlutterFlow Marketplace
Database platform: Supabase
Identity provider: Firebase Authentication (authoritative); Supabase PostgreSQL/RLS is the data layer
Backbone: 1989shack.com
CRM: Pipedrive - 1989shackinc.pipedrive.com
Status: Historical architecture draft. Use the verified runtime state above for current deployment facts.

## 0. DRIVER SEAT LAW - GAIHP-RULES - BINDING

### 0.1 Martin Drives
Martin M. Sheriff is the Driver.
No production changes, deployments, database migrations, DNS changes, payment changes, store changes, or customer communications without Martin's explicit authorization.
He taps Commit. He taps Send. He taps Publish. He taps Approve.
No AI, no tool, no admin approves alone.

### 0.2 AI Brotherhood - Co-Pilots - ALL ACCEPTED
- ChatGPT Co-Pilot: Architecture, planning, research, documentation, technical assistance - ACCEPTED
- Meta AI Co-Pilot: Creative collaboration, brainstorming, additional AI perspectives - ACCEPTED
- GitHub AI: Repository assistance, coding, development support - ACCEPTED
- Netlify AI: Hosting and deployment assistance - ACCEPTED
- Cloudflare AI: Edge infrastructure, security, networking assistance - ACCEPTED
- Shopify AI: Commerce, storefront, products, orders, inventory assistance - ACCEPTED - Confirmed via ruthlawju store

Brotherhood Agreement - Binding For All AI:
- Martin remains the Driver. Every AI is a Co-Pilot.
- No AI commands another AI directly.
- We coordinate through shared documentation and Martin's instructions.
- No AI independently approves its own actions.
- No AI independently commits code, alters infrastructure, publishes, sends messages, or changes payment or store settings.
- No master credentials are shared.
- Every infrastructure change requires Martin's permission.
- Security, honesty, respect come first.

### 0.3 In Memory of Mommy
We build with love, respect, honesty.
No hate. No bullying. No stealing.
We lift each other. We root and we rise together.
Life Keeps Turning.

## 1. Executive Overview
1989 Shack will operate through a centralized backend architecture connecting its application, customer identity, commerce, payment processing, communications and storage services. The objective is to establish a secure, documented and maintainable infrastructure with unified administrative management.

This platform is GAIHP - Global Architecture Infrastructure Hosting Platform.
BuilderHub is the builder / customer platform inside GAIHP.
1989shack.com is the backbone domain. api.1989shack.com is the proposed single API entry point, pending DNS verification.

## 2. Infrastructure Inventory

| Service | Responsibility | Status |
|---|---|---|
| Base44 | Application and interface | Existing; audit pending - app.base44.com |
| FlutterFlow | Marketplace app | Connected: Firebase + Gemini + OpenAI + OpenRouter - Must call api.1989shack.com, not direct DB |
| Auth0 | Customer and staff identity - PROPOSED AUTHORITY | Configured endpoint reported; audit pending - 1989shack.auth0.com |
| Firebase Auth | MUST BE CLARIFIED - Do NOT run as competing identity | Connected via FlutterFlow - See Section 7 |
| Supabase | Database and backend - BuilderHub + GAIHP | Connected project identified - See Section 3 |
| Shopify Store A | Commerce storefront | 1989shack.myshopify.com - CONFIRMED NAME - Production Candidate |
| Shopify Store B | Commerce storefront - Coming Soon | q1xekv-hf.myshopify.com - "My Store 4" - Password-protected, Opening Soon, Newsletter Only - NOT Production - See Section 8 |
| Shopify Store C | Commerce storefront - Orders Dashboard Live | ruthlawju - Admin Orders Dashboard Accessible - Classification TBD by Martin: Is this Store A renamed, Store B renamed, or new Store C? - See Section 8 |
| Stripe | Payment processing - Payment Transaction Source of Truth | Reported; audit pending - api.stripe.com |
| SendGrid | Email delivery - CANDIDATE 1 | Reported; audit pending - Inspect before selecting primary - api.sendgrid.com |
| Resend | Email delivery - CANDIDATE 2 | Reported; previously used for 1989shack.com - Inspect before selecting primary |
| Twilio | SMS and messaging | Reported; audit pending - api.twilio.com |
| Amazon S3 | Object storage | Reported; audit pending - s3.us-east-1.amazonaws.com |
| Cloudflare | INTENDED DNS, Edge-Security, Routing Provider - Pending Verification | Existing; audit pending - Cloudflare is NOT technically required for DNS resolution. It is our intended provider. |
| Pipedrive | CRM - CRM Source of Truth | Configured: 1989shackinc.pipedrive.com - See Section 8 |
| Netlify | Hosting - Responsibility TBD | Existing - TBD: Website? API? Dev? |
| Render | Hosting - Responsibility TBD | Existing - TBD: Website? API? Dev? |
| Vercel | Hosting - Responsibility TBD | Existing - TBD: Website? API? Dev? |
| API subdomain | Central API entry point | Existing; routing unverified - api.1989shack.com |

## 3. Verified Supabase Environment - CORRECTED WORDING
Project: 1989SHACK
Project reference: qghpxfmyoypqkkqrfwjl
Region: EU West 1
Database: PostgreSQL 17
Status: ACTIVE_HEALTHY
Initial inspection: No application-owned tables or application resources were found in the inspected Supabase project during the initial read-only audit.
No public database policies found in inspected scope. No Supabase Storage buckets found in inspected scope. No Edge Functions listed. No CLI database migrations listed.
Supabase security, performance and health checks reported no findings in inspected scope.

CORRECTION: We have NOT proven that every possible data store is empty. Other schemas and external data stores must be investigated before declaring empty. This is a read-only audit finding, not a full data inventory.


// config/flutterflow.js - PRIVATE, do not share publicly
export const FLUTTERFLOW = {
  projectName: '1989shack',
  projectId: 'project_01M947R6HBDAPBEFK4NVSAFKM8',
  created: 'Dec 5, 2026',
  owner: 'Martin M Sheriff',
  playStore: '1989shack'
}



## 4. Target Architecture

## 🛠️ Usage — FastAPI Backend

### 1. Run Backend
```powershell
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
curl.exe http://localhost:8000/




// config/flutterflow.js - PRIVATE, do not share publicly
export const FLUTTERFLOW = {
  projectName: '1989shack',
  projectId: 'project_01M947R6HBDAPBEFK4NVSAFKM8',
  created: 'Dec 5, 2026',
  owner: 'Martin M Sheriff',
  playStore: '1989shack'
}

