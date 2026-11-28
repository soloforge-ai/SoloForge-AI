# SoloForge AI Current Work

## Owner Decision Update — 2026-11-29: Publora RETIRED

- Owner explicitly approved complete removal of the Publora integration and confirmed there are no scheduled posts to cancel or migrate.
- Publora is **RETIRED**, not reusable or compatibility-preserved. Remove its backend adapter/routes, frontend connection and scheduling UI, provider metadata sync, provider-specific tests and active documentation references.
- The content workflow ends at reviewed output and local Save / Export. No external publishing integration is part of the active product path.
- Historical sprint notes below that mention Publora describe superseded plans only; they are not current implementation guidance.
- This cleanup is limited to a development branch and Draft PR. No merge, deployment, production DB migration, or production mutation is authorized.


> Human-maintained source of truth for owner-approved priorities and closure decisions.
>
> This file MUST NOT be overwritten by Project Scanner output.

## Current Cycle Status

**CLOSED — Development Scope Complete; Outstanding Verification Documented**

**Owner approval / closure date:** 2026-10-31 (31 October 2026).

**Closed initiatives:** Owner Identity V2 (P0 development scope) and Pollinations OAuth / BYOP development cycle.

**Historical next focus (owner-approved 2026-10-31):** Post-Sprint Cleanup Audit — Dead Code, Duplicate Systems & PR Reconciliation — originally **STRICT READ-ONLY**. The owner's 2026-11-29 authorization supersedes that boundary only for the specifically approved Publora retirement and Git delivery scope. All unrelated cleanup, PR closure, merge and deployment work remains unauthorized.

### Post-Sprint Cleanup Audit — Approved Scope (2026-10-31)

- Inspect potential dead code and unused functions, modules, routes, Flutter widgets, services, adapters and dependencies; confirm runtime references, dynamic imports, CI/build use and security implications before recommending removal.
- Identify duplicate implementations and legacy components potentially superseded by merged Owner Identity V2, Pollinations OAuth/BYOP and other completed work; preserve compatibility and fail-closed execution controls.
- Reconcile **all currently open PRs** against current `main`, merged equivalents and owner decisions. Classify each as **CLOSE CANDIDATE**, **KEEP**, **MERGE CANDIDATE**, or **ARCHIVE CANDIDATE**, with exact evidence and rationale. A merged equivalent does not by itself justify closing a PR without checking unique changes.
- Produce a concise, prioritized evidence-based cleanup recommendation with file/PR references, risk, dependencies and uncertainty. Do not treat a static no-reference search as sufficient proof of dead code.
- **Execution boundary:** read-only discovery only. Do not close PRs, delete branches, modify/remove code, commit cleanup patches, merge candidate PRs, deploy or run live/billable providers under this audit authorization. Subsequent cleanup actions require separately approved execution scope.

## Closure Decision and Evidence Boundary — 2026-10-31

- **Owner Identity V2 — DEVELOPMENT SCOPE COMPLETE (owner-accepted).** The isolated Owner Registry, backend/session validation and frontend/API integration have been implemented with offline verification evidence. GitHub OAuth is the owner-selected primary login, with verified Owner Registry binding required; OAuth alone is not Owner authorization. This closure does **not** certify production migration, current deployment configuration, or production login/session/logout E2E.
- **Pollinations OAuth / BYOP — DEVELOPMENT SCOPE COMPLETE (owner-accepted).** PR [#212](https://github.com/soloforge-ai/SoloForge-AI/pull/212) was merged on 2026-10-28 at `ad0cb4ea1b06677c19c6c82380ec97e9f121da59`. Connection/SK verification has been reported; do not infer live image-generation E2E or paid-provider execution from the merge. Live generation and spending remain OFF by default unless separately authorized.
- **Cancelled / superseded rollout:** Email OTP activation and SMTP delivery are not required for the selected GitHub OAuth-first login. Email OTP implementation may remain disabled in source; do not interpret this decision as authorization to delete it.
- **Not planned in this cycle:** Expansion of provider account management beyond verified binding needed for the accepted scope.
- **Retained for compatibility:** Legacy authentication components during verified transition. No automatic removal or insecure fallback from rejected V2 identity to legacy tokens.
- **DEFERRED — no near-term schedule:** Pollinations SK expiration handling, reconnect policy, credential retention/history and cleanup. These are future lifecycle improvements, not current sprint blockers.
- **Verification boundary:** Distinguish owner acceptance of development scope, merged code and offline tests from live production E2E. Any future production cutover, migration, deployment, worker enablement, paid provider use or destructive cleanup requires separate authorization.

## Source-of-Truth Date

2026-10-31

## Post-Sprint Delivery Update — 2026-11-09 (Evidence Reconciliation)

> This addendum records verified Git delivery after the 2026-10-31 closure. It does **not** reopen closed initiatives, replace the owner's cleanup-audit priority, authorize a deployment, or certify production readiness.

### Verified Git Delivery

- **Product Promo Backend — MERGED:** PR [#234](https://github.com/soloforge-ai/SoloForge-AI/pull/234), squash merge commit `78bce74f293a74fe6a39b261517186227a689cba`.
- **Product Promo Flutter — MERGED:** PR [#233](https://github.com/soloforge-ai/SoloForge-AI/pull/233), squash merge commit `4822e53d30ab14cd4af15d309d155506ed0f7aca`.
- **Verified Git baseline at handoff:** `main` SHA `4822e53d30ab14cd4af15d309d155506ed0f7aca` (GitHub readback 2026-11-09; reverify on resume).
- **PR-head CI:** Backend #234: Asset Forge Backend Test, Flutter Asset Forge Test and Graphify Architecture Map successful. Frontend #233: Flutter Asset Forge Test and Graphify Architecture Map successful. These results are not production E2E evidence.
- **Product Promo release boundary:** Backend `SOLOFORGE_PRODUCT_PROMO_ENABLED` requires explicit `true`; disabled routes return HTTP 404. Flutter `bool.fromEnvironment('SOLOFORGE_PRODUCT_PROMO_ENABLED', defaultValue: false)` hides/disables the feature by default. This describes merged source behavior, **not** independently verified production environment values.
- **Owner Identity V2 and Pollinations OAuth/BYOP:** Retain the 2026-10-31 owner-accepted **DEVELOPMENT SCOPE COMPLETE** decisions; neither is promoted to production-E2E verified.

### Unverified / Release Boundaries

- **Production runtime — NOT VERIFIED:** Render deployed commit, Auto Deploy configuration, runtime feature flags, workers, publishing, spending controls and post-merge smoke/E2E.
- **Product Promo Android native E2E — NOT VERIFIED:** playback/seek, background/resume, export/save/cancel, share and usability.
- **Product Promo storage/recovery — NOT VERIFIED:** media durability across backend instances, stranded `RENDERING` jobs, crash recovery, backup and rollback.
- **Asset Forge visual QA — OPEN:** white fringe/jagged-edge issue remains a commercial-readiness boundary.
- No deploy, feature activation, workers, publishing, production mutation or live/billable provider invocation was authorized by the Product Promo merge scope. Git merges alone do not prove whether any external auto-deployment occurred.

### Next Recommended Action — Requires Its Own Authorization

**P0: STRICT READ-ONLY Production Readiness Preflight.** Reconfirm repository identity/current `main` SHA and the current protocol/sprint; inspect Render service identity/deployed SHA/Auto Deploy and runtime configuration (without disclosing secrets); verify Product Promo flag, workers, publishing and spending controls remain fail-closed; report evidence, discrepancies and blockers. Do not deploy, activate features, publish, spend, or mutate production.

**After P0:** plan and perform owner-authorized Android-native Product Promo E2E and media durability/crash-recovery verification in a safe test environment. Decide on any controlled deployment only after release prerequisites and separate explicit owner approval.

**Existing owner priority preserved:** The 2026-10-31 Post-Sprint Cleanup Audit authorization remains **STRICT READ-ONLY**. This addendum does not grant permission to execute that audit's proposed cleanup, close PRs or delete branches.

---

## Historical Record

The sections below preserve earlier plans and evidence for traceability. Any historical "active" status or email-first activation gate below is **superseded by the closure decision above**. Historical notes are not authorization to resume work.

---

## Previous Initiative — Paused

**SoloForge State Reset / Content Factory E2E Proof Preparation** is paused by the owner's newer priority decision. The historical sequence, rationale, and evidence below are retained for traceability and are not instructions to execute while Owner Identity V2 is active.

---

## Why This Reset Exists

SoloForge implementation has advanced beyond the previous Product-to-Post documentation.

The repository now contains working foundations for content jobs, idea analysis, AI generation, asset generation, branding, TTS, final rendering, Publora publishing, analytics, Telegram workflows, Android APK builds, and Render production checks.

The immediate risk is no longer lack of features.

The immediate risk is that documentation, open branches, and end-to-end verification do not clearly identify what is production-ready versus merely implemented.

Therefore this cycle freezes feature expansion and performs a state reset before additional product growth.

---

## Active Sequence

The owner-approved sequence is:

### 1. Update Source of Truth

Synchronize the main project documents with the implementation state as of 2026-10-01.

Required state labels:

- **PRODUCTION / VERIFIED** — proven in the relevant production path
- **IMPLEMENTED / NEEDS E2E** — code exists but the complete production workflow is not yet proven
- **RETAINED** — working or reusable infrastructure retained without being the active roadmap driver
- **EXPERIMENTAL / OPEN PR** — not part of production `main`
- **FROZEN** — must not expand without owner approval

### 2. PR Cleanup

Review open pull requests and explicitly classify each as:

- MERGE
- CLOSE
- ARCHIVE
- KEEP

The purpose is to restore `main` as the single clear production baseline.

### 3. Content Factory E2E Proof

Run one real content idea through the actual workflow:

```text
Idea
→ Analyze / MiniBoss
→ AI Generate
→ Review
→ Approve
→ Asset Generation
→ SoloForge Branding
→ TTS / Final Render when required
→ Ready to Publish
→ Publora
→ Real Published Post
```

### 4. Idea #003 Validation Loop

Only after the Content Factory E2E path is green:

```text
Audience / Pain
→ Content
→ Lead Magnet
→ Lead Capture
→ Validation
→ Offer
→ Pre-sell
→ Build
→ Deliver
```

Core business rule:

> **Don't build inventory. Build validated offers.**

---

## Current Definition of Done

The current milestone is complete only when one real content job:

1. begins from a real idea inside SoloForge;
2. receives an analysis / MiniBoss decision;
3. produces usable AI-generated content;
4. is reviewable by the user;
5. is explicitly approved;
6. receives the required asset;
7. carries SoloForge branding;
8. completes audio/render stages when its route requires them;
9. reaches `READY_TO_PUBLISH`;
10. is submitted through Publora;
11. reaches a real publishing destination;
12. has traceable evidence for the major state transitions.

A component test or green CI job alone does not satisfy this Definition of Done.

---

## Verified / Retained Foundations on main

The following implementation foundations are present and should be preserved:

### Product / Discovery

- Product Catalog and discovery
- Feed Processor
- MiniBoss scoring and ranking
- Product Intelligence / Product Forge foundations

### Content Operations

- Content Job model and API
- idea analysis
- content-format recommendations
- review/edit/approve workflow
- content state management
- content analytics foundations
- performance ingestion / feedback foundations

### AI / Creative

- multi-provider text-generation infrastructure
- Asset Forge v1
- Pollinations image-generation infrastructure
- local asset fallback
- SoloForge AI visual branding
- Character Memory bridge used by Asset Forge
- output-quality processing

### Media

- Edge TTS integration
- audio worker
- subtitle generation
- final FFmpeg render
- Supabase media storage paths

### Publishing

- Publora publishing integration
- publishing-account validation
- publish-now / scheduling flow
- publish submission atomically claims `READY_TO_PUBLISH` jobs with no `publora_post_id` as `PUBLISHING` / `PENDING` before calling Publora; competing claims return HTTP 409 without submitting
- ambiguous submission outcomes remain `PUBLISHING` / `PENDING` with no post ID for manual reconciliation; do not reset or automatically retry these jobs
- publishing-status synchronization

### Platform / Delivery

- Flutter application
- FastAPI backend
- Render deployment blueprint
- Android APK GitHub Actions build
- Render production smoke workflow
- Supabase-backed runtime data
- retained Telegram integrations

---

## Implemented but Still Requires E2E Proof

Do not label the following as fully production-proven until the E2E milestone is complete:

- one continuous Idea → Publish workflow
- live text provider behavior within that exact tested workflow
- automatic progression through all required workers for one real job
- real Publora publication from the same job
- real platform publication confirmation
- performance feedback from the published result
- unattended 24/7 operation

---

## Known Current Risks

### 1. Documentation Drift

Previous documentation still described the early-September Product-to-Post / provider-qualification phase even though the repository had progressed substantially.

This State Reset corrects the human-maintained source of truth.

### 2. Open PR Drift

Multiple open pull requests represent alternative or unfinished directions.

They must not be assumed to be production merely because code exists in a branch.

### 3. Partial Verification

Current automated smoke coverage proves important backend / Asset Forge health but does not prove the full content production chain.

### 4. Media Quality Follow-up

Subtitle timing quality remains a known area of active/open work and must be judged separately from core state-machine correctness.

---

## Retained Completed Product

Asset Forge v1 remains **Working Product #1** after owner-accepted Android E2E evidence on 2026-09-04.

Its retained contract remains:

- 4 poses
- 1 AI generation
- local review / fix / export
- no automatic paid regeneration by default

Non-blocking visual polish must not reopen the whole product unless it blocks the active E2E path.

---

## Frozen / Not Active Roadmap Drivers

Do not expand unless the owner explicitly changes priority:

- Chat Prawtwan expansion
- Idea Flow / Telegram Idea Inbox expansion
- SoloForge Income Engine P2+
- new agent systems
- new memory systems
- billing
- unrelated product verticals
- broad architecture refactors

---

## Explicit Non-Goals Until E2E Is Green

Do not add:

- another content engine
- another AI provider solely for experimentation
- another social-publishing architecture
- new autonomous agents
- new product verticals
- broad UI polish
- billing
- large refactors

If an E2E failure exposes a blocker, fix the smallest blocker only.

---

## Architecture Rule

`docs/CURRENT_SPRINT.md` describes human-approved current development intent.

`docs/ROADMAP.md` describes human-approved product direction.

Project Scanner describes observable repository structure and implementation signals.

These concepts must remain separate.

---

Last updated: 2026-10-01 — SoloForge State Reset established. Active gate is Source of Truth → PR Cleanup → Content Factory E2E Proof → Idea #003 Validation Loop.

---

## Historical Task Board Archive (Superseded)

The following is the verbatim historical snapshot formerly stored in
`.ai/AI_TASK.md` (v1.8.0). It is retained **for traceability only**, not as
a current task list, authorization, or instruction to resume old initiatives.
The active priorities and owner approvals above take precedence.

````text
# SoloForge AI Task Board

Version: v1.8.0

---

# Purpose

This document represents the current working state of the SoloForge AI project.

It provides AI assistants with a concise snapshot of active work, completed foundations, frozen initiatives, and the next safe development direction.

---

# Current Work

Title

SoloForge Product-to-Post — Text Model Qualification + E2E Preparation

Status

In Progress

Primary Source of Truth

`docs/CURRENT_SPRINT.md`

---

# Active Product Objective

Prove the original commercial workflow with one real product:

```text
Product
→ Extract / load product data
→ Evaluate product opportunity
→ Select selling angle
→ Generate creative + caption
→ Review
→ Export ready-to-post package
```

The next product milestone must prove this flow before unrelated architecture expansion.

---

# Completed In Current Cycle

- Cleanup Scope Reset #1 merged.
- Product-to-Post is the active product direction.
- Chat Prawtwan and Developer Tools Home entry points were removed.
- Confirmed dead/legacy Flutter Product/Sticker/Test implementations were removed.
- Text Model Qualification Harness merged.
- Live Text Qualification Runner merged and is available through GitHub Actions.
- Project Scanner roadmap authority is separated from human product planning: scanner implementation suggestions belong in `tools/scanner/output/IMPLEMENTATION_ROADMAP.md`, while `docs/ROADMAP.md` is human-maintained product direction.

---

# Current Gate

1. Obtain a usable live qualification result for a text provider.
2. Treat workflow execution success and model qualification success as separate outcomes.
3. Do not switch the production ContentEngine provider without explicit owner approval.
4. Inspect the existing Product Forge path for only the smallest missing Product-to-Post gaps.
5. Run one real product end-to-end and verify a useful, reviewable, manually exportable ready-to-post package.

---

# Completed Product Scope Retained

Asset Forge v1 remains closed as Working Product #1 after owner-accepted Android E2E evidence on 2026-09-04.

Its default product contract remains 4 poses / 1 AI generation, with local review/fix/export and no automatic paid regeneration.

GitHub Issue #48 tracks residual light fringe as non-blocking output polish.

---

# Frozen Capabilities / Initiatives

The following remain in the repository but are not active roadmap drivers:

- Chat Prawtwan MVP
- Supabase-backed Telegram Idea Inbox / Idea Flow
- SoloForge Income Engine P1

Income Engine P1 remains valid historical work. `P2 — Opportunity Library v0` and later Income Engine expansion are frozen and must not proceed unless the owner explicitly re-authorizes them.

---

# Verified Shared Foundations

Retain shared infrastructure only where it supports active components or has an existing runtime dependency.

Current examples include:

- Product Catalog and discovery
- Feed Processor and MiniBoss
- Product Intelligence and Product Forge
- Content Engine and prompt infrastructure
- Pollinations OAuth/session handling used by Asset Forge
- Character Memory bridge currently used by Asset Forge runtime
- Asset Forge output-quality processing
- Text Model Qualification Harness
- Live Text Qualification Runner

Do not expand these systems merely because future extensions are possible.

---

# Product Principle

SoloForge should produce useful business output, not merely accumulate subsystems.

For the active cycle, the governing question is:

> Can one real product enter SoloForge and leave as a useful, reviewable, ready-to-post package?

Engineering completion alone is not sufficient if the user still cannot complete that product workflow.

---

# Explicit Non-Goals

Do not add or expand without explicit owner approval:

- new agents
- new memory systems
- billing
- autonomous posting
- unrelated verticals
- broad architecture refactors
- Income Engine P2+

---

# AI Instructions

When starting a new task:

1. Read PROTOCOL.md.
2. Read AI_CONTEXT.md.
3. Follow AI_RULES.md.
4. Review this task board.
5. Read `docs/CURRENT_SPRINT.md` for human-approved development state.
6. Read `docs/ROADMAP.md` for human-approved product direction when longer-horizon intent is relevant.
7. Prefer ACTIVE/current Product-to-Post decisions over superseded or frozen Income Engine direction.
8. Treat Asset Forge v1 as a retained component, not the active roadmap by default.
9. Do not restart Income Engine expansion, Chat Prawtwan expansion, Idea Flow expansion, or unrelated infrastructure without explicit owner approval.
10. Prefer the smallest change that advances the real Product-to-Post workflow.
11. Do not infer human intent from generated scanner output.

---

# Notes

Human-approved active development state lives in `docs/CURRENT_SPRINT.md`.

Human-approved product direction lives in `docs/ROADMAP.md`.

Generated scanner reports describe observed implementation and must not replace human sprint state or product direction.

Scanner-generated implementation roadmap output belongs in `tools/scanner/output/IMPLEMENTATION_ROADMAP.md`.

---

End of Task Board
````
