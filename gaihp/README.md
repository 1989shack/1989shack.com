# GAIHP — Global Architecture Infrastructure Hosting Platform

**Owner:** 1989shack Inc. — GAIHP  
**CEO:** Martin M Sheriff  
**Website:** https://1989shack.com  
**Governance:** 1989SHACK-ORIGIN-CORE (Private)  
**Status:** Draft-Only — No Production Secrets

## What is GAIHP?

GAIHP is the architecture and infrastructure platform for 1989shack Inc.

It is NOT a single website. It is the system that connects:

- **1989shack Inc. — GAIHP** — Company ownership and strategic governance
- **1989shack.com** — Company website and digital identity
- **GAIHP** — Architecture and infrastructure platform (this folder)
- **1989SHACK-ORIGIN-CORE** — Core identity, architecture and source of truth (Private)
- **GitHub: 1989shack** — Source code and engineering history
- **BuilderHub — joinbuilderhub.com** — Public building, project visibility and community

Third-party platforms (GitHub, Vercel, Netlify, Render, Supabase, Cloudflare, Firebase) are **tools and hosts**, NOT company-owned infrastructure.

## What Lives Here (Public-Safe Only)

- `manifest.json` — Public identity, no secrets
- `config/config.example.json` — Empty variable names only, no real values
- `architecture.md` — Public architecture overview, no secrets
- `api/README.md` — Public API spec only
- `docs/attribution.md` — Locked attribution

## What Does NOT Live Here

- ❌ NO secrets, tokens, passwords, API keys
- ❌ NO `.env` files
- ❌ NO database credentials
- ❌ NO Cloudflare tokens, Supabase service keys
- ❌ NO memorial files — Memorial is NOT READY TO SHARE
- ❌ NO private infrastructure inventory

Private infrastructure lives in **1989SHACK-ORIGIN-CORE (Private)** only.

## Core Rules

1. **One Company. One Architecture. Clear Ownership.**
2. **Fail Closed** — If credentials missing, stop. Never fallback to root / empty password.
3. **No Secrets in Public Repo** — Ever.
4. **CEO Approval Required** — Martin M Sheriff approves all production changes.
5. **Tools Only** — Meta AI and ChatGPT AI are tools only. 1989shack.com is independently operated by 1989shack Inc. — GAIHP.

## How Deploy Works

1. Edit on phone (Acode) or computer
2. Push to GitHub branch
3. Draft PR → Review → Approve
4. GitHub triggers Vercel / Netlify / Render
5. Vercel / Netlify / Render deploys from GitHub
6. Cloudflare serves https://1989shack.com

Phone server OFF + Computer OFF = Site still live, because production is in the cloud.

Life Keeps Turning. We Build With Purpose.