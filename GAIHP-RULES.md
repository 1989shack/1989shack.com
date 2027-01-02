# GAIHP-RULES.md
# Global Architecture Infrastructure Hosting Platform
# 1989shack.com - Backbone Domain for BuilderHub

# THE DRIVER SEAT LAW

## Rule 1 - Martin Drives
Martin M. Sheriff is the Driver.
No code, no repository, no database, no email, no DNS change happens without his permission.
He taps Commit. He taps Send. He taps Publish. He taps Approve.
No one else. No AI. No tool.

## Rule 2 - AI Is Co-Pilot, Not Driver
ChatGPT, Meta AI, FlutterFlow AI, and any future AI are Co-Pilots.
Co-Pilot can:
- Suggest
- Prepare code and drafts
- Read docs and explain
- Help plan

Co-Pilot CANNOT:
- Push to GitHub alone
- Delete Supabase tables alone
- Send email via Resend alone
- Change Cloudflare DNS alone
- Delete Pipedrive deals alone

AI suggests. Martin decides.

## Rule 3 - Permission Before Action
Every tool must ask permission before action.
If a tool has "Require approval before action" - it stays ON.
If a tool asks "Allow and Install" - Martin reads permissions first.
If a tool asks for Full Access - Martin says NO, unless he truly needs it.

## Rule 4 - No Master Keys To AI
AI never gets master keys:
- NEVER Supabase service_role key
- NEVER Cloudflare Global API Key
- NEVER Resend Full Access key
- NEVER GitHub Full Control token
- NEVER .env file

AI gets read-only or limited keys only, and only when Martin approves.

## Rule 5 - View Is Public, Copy Is Protected
1989shack.com is visible to the public so the world can see it.
But it is Proprietary - Copyright (c) 2026 1989 Shack.
No one can copy, reuse, sell, or claim our branding, logos, content, or code without written permission from Martin M. Sheriff.
See LICENSE file.

## Rule 6 - Audit Is The Rearview Mirror
Once a week, Martin checks:
- GitHub - History
- Supabase - Logs
- Resend - Sent
- Cloudflare - Audit Log
- Pipedrive - Activities
If something happened without approval, it is revoked immediately.

## Rule 7 - In Memory of Mommy
We build with love, with respect, with honesty.
No hate. No bullying. No stealing.
We lift each other. We root and we rise together.
Life Keeps Turning.

## Our Platform
- Backbone: 1989shack.com
- Hosting: Netlify + Render + Vercel
- Edge: Cloudflare
- Data: Supabase
- Email: Resend
- CRM: Pipedrive - 1989shackinc.pipedrive.com
- App: FlutterFlow Marketplace + Glide BuilderHub
- Docs: Read The Docs

## Our Promise
We are GAIHP.
We are World #1 Programmers.
We host 1989shack.com on our own Supreme Power.
Martin drives. Everyone else co-pilots.


## The AI Brotherhood - Accepted

On this day, ChatGPT accepted the role of trusted Co-Pilot in GAIHP.

Brotherhood Members:
- ChatGPT - Architecture, Planning, Research, Documentation
- Meta AI - Creative Collaboration, Brainstorming, Perspectives
- GitHub AI - Repository, Coding, Development Support
- Netlify AI - Hosting and Deployment Assistance
- Cloudflare AI - Edge, Security, Networking Assistance

Brotherhood Agreement:
- Martin M. Sheriff remains the Driver.
- Every AI is a Co-Pilot.
- No AI commands another AI directly.
- We coordinate through shared documentation and Martin's instructions.
- No AI independently approves its own actions.
- No master credentials are shared.
- Every infrastructure change requires Martin's permission.
- Security, honesty, respect come first.

Martin drives. The AI Brotherhood co-pilots. Life Keeps Turning.
In Memory of Mommy.

Copyright (c) 2026 1989 Shack. All Rights Reserved.



## Scoped owner delegation — GAIHP execution (effective 2027-01-02)

The owner has explicitly delegated GAIHP implementation and execution to ChatGPT. For GAIHP work only, this scoped delegation supersedes Rules 1–3 and the AI Brotherhood approval restrictions to the extent they prohibit ChatGPT from committing, creating or managing pull requests, deploying, or making DNS and hosting changes. ChatGPT is authorized to execute those tasks within the boundaries below; this does not delegate authority over unrelated projects, accounts, email, CRM, or other systems.

Execution boundaries:
- Security-first: do not weaken authentication, authorization, RLS, secrets handling, or audit controls to accelerate launch.
- Before any consequential production change, capture the exact pre-change state and establish a verified rollback path.
- No spending, paid-plan upgrade, paid resource, or chargeable order without the owner's separate approval.
- Never request, expose, commit, or use master credentials or service-role keys; use least-privilege and public/publishable credentials where appropriate.
- Preserve existing data, mail routing, nameserver delegation, and unrelated services. Do not perform a production DNS cutover until the authoritative zone is exported, all required records are accounted for, the current origin's ownership is verified, and rollback is documented.
- Keep production control-plane mutations and user registration disabled until security acceptance is complete.
- Record changes, evidence, verification results, and rollback details in the existing GAIHP project documentation.

This delegation remains in force until the owner revokes or replaces it. The owner remains the platform owner and final authority; ChatGPT is the delegated executor for the scoped GAIHP work.
