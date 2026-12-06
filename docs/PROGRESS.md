PROGRESS REPORT — Examiner MVP
================================
Updated: 6 December 2026

OVERALL PROGRESS: ~40% complete (estimate; UI phase finished, backend not started)

PHASE STATUS
------------
✅ Step A: Plan restatement and blocking questions
✅ Step B: Scaffold script created and executed
✅ Step C: UI-1 through UI-5 complete and tested; UI approved

UI-1 FOUNDATIONS — COMPLETE
---------------------------
  ✅ Settings and .env.example (app/config.py) — setting names are UPPERCASE (settings.SECRET_KEY, settings.ENV)
  ✅ FastAPI app factory with lifespan (app/main.py)
  ✅ Security headers middleware (app/security.py) — CSP with nonce, nosniff, Referrer-Policy, X-Frame-Options, Permissions-Policy
  ⏳ HSTS — listed in the earlier report, but not set by the middleware reviewed (add in B6)
  ✅ Signed-cookie session management — HttpOnly, SameSite=Lax, Secure outside development
  ✅ CSRF double-submit cookie — signed token, now bound to the session cookie
  ✅ Current-user dependency and require_user
  ✅ In-process rate limiter per user/IP (app/rate_limit.py) — token bucket, limits read from settings, burst 10 user / 20 IP
  ✅ Log hygiene filter (app/logging_setup.py)
  ✅ Generic error pages and exception handlers (app/errors.py)
  ✅ Service interfaces (app/services/contracts.py) — 7 Protocols, now @runtime_checkable
  ✅ Service factory with demo guard (app/services/factory.py)
  ✅ Typed view models (app/schemas.py)
  ✅ Demo in-memory state per user (app/demo/demo_data.py) — 2 users, 1 MSc dissertation, 25 sections, 13 findings, ledger items and spine
  ✅ Demo service implementations (app/demo/demo_services.py)
  ✅ Landing, health, login and logout routes
  ✅ Projects list, create, detail, delete routes
  ✅ Templates, macros and academic CSS theme

UI-2 PROJECTS & PROJECT DETAIL — COMPLETE
-----------------------------------------
  ✅ GET /projects, POST /projects
  ✅ GET /projects/{id} — version list, upload form, delete
  ✅ POST /projects/{id}/upload — demo records filename only; now checks project ownership
  ✅ POST /projects/{id}/delete

UI-3 OUTLINE, RUN AUDIT, PROGRESS — COMPLETE
--------------------------------------------
  ✅ GET /documents/{id}/outline
  ✅ POST /documents/{id}/outline — demo, not persisted; now checks document ownership
  ✅ POST /documents/{id}/analyze — quota check; now checks document ownership
  ✅ GET /documents/{id}/progress — now picks the latest job
  ✅ GET /jobs/{id}/status — time-based demo progression
  ✅ Saving the finished job as completed and document as ready
  ✅ Vanilla JS polling (app/static/progress.js)
  ⏳ GET /documents/{id}/ledger — route exists; page and template not verified

UI-4 REPORT & COMPARE — COMPLETE
--------------------------------
  ✅ GET /documents/{id}/report — summary, filters, finding cards
  ✅ POST /findings/{id}/action — acknowledge, dispute, dismiss
  ✅ GET /projects/{id}/compare — New, Still open, Resolved
  ✅ Fingerprint-based diff

FIXES MADE DURING UI-5
----------------------
  ✅ Sign-out failing on first click: routes were replacing the CSRF token after the page rendered (confirmed in browser walkthrough)
  ✅ CSRF tokens bound to session
  ✅ /dev-login now checks CSRF
  ✅ Rate limiter returns 429 with Retry-After, ignores X-Forwarded-For, keeps security headers
  ✅ Demo guard now resolves all services before checking (previously passed even in production)
  ✅ CSP nonce set before the page renders
  ✅ Log filter now checks %s arguments and drops exception messages
  ✅ Ownership checks added to upload, outline update and analyze
  ✅ Models: User.findings / Finding.owner relationship, Document.findings foreign key, duplicate fingerprint index
  ✅ Removed the nested examiner/examiner copy (deletion to be committed)

SECURITY FOUNDATIONS
--------------------
  ✅ Signed session cookies (user id only, 14-day expiry)
  ✅ CSRF on state-changing routes reviewed and tested
  ✅ Security headers, including on 429 responses
  ✅ Rate limiting
  ✅ Access control on pages and POST actions tested (404 for another user's items)
  ✅ Dev login only in development
  ✅ Demo guard blocks startup with demo services outside development
  ⚠️ Log hygiene limit: short document text placed directly in a message is NOT caught. Never log it.

TESTS — 84 PASSING (last confirmed run)
---------------------------------------
  ✅ tests/security/test_csrf.py
  ✅ tests/security/test_access_control.py
  ✅ tests/security/test_post_ownership.py
  ✅ tests/security/test_demo_guard.py
  ✅ tests/security/test_log_hygiene.py
  ✅ tests/security/test_rate_limits.py
  ✅ tests/unit/test_demo_services.py
  ✅ test_db.py (run separately against a temporary database)
  ⏳ Dedicated landing page + security headers test

DATABASE
--------
  ✅ app/db.py and app/models.py — 15 tables
  ✅ Alembic baseline 11ff3a1a351c
  ✅ Upgrade and alembic check pass on an empty temporary database
  ⏳ State of examiner.db not confirmed (run: alembic current)

DOCS — NOT YET UPDATED
----------------------
  ⏳ docs/UI_MAP.md, BACKEND_NEEDS.md, ASSUMPTIONS.md, ARCHITECTURE.md, SECURITY.md
     The restored copies in examiner/docs are very small (under 100 bytes each).
     Check the repo-root docs/ folder for fuller versions.

UI-5 CLOSE-OUT
---------------------------------
  ✅ Tests passing, browser walkthrough done, UI approved
  ⏳ Update docs (UI_MAP, BACKEND_NEEDS, ASSUMPTIONS, ARCHITECTURE, SECURITY)
  ⏳ Check .gitignore (.env, .venv/, *.db, __pycache__/), then commit

NEXT IMMEDIATE STEPS (START B1)
-------------------------------
1. Confirm UUID as the ID type (recommended)
2. Share app/db.py, app/schemas.py, app/services/contracts.py
3. Build repositories and the real ProjectService

BACKEND NEEDS — SETTLE BEFORE OR DURING B1
------------------------------------------
Data mismatches (demo vs database)
  - IDs: routes, sessions and view models use int; models use 36-character strings
  - Finding categories: demo uses e.g. "Objectives", "Claims"; FindingCategory has structure, argument, evidence, etc.
  - Document status: demo uses "processing", which is not in DocumentStatus

Model decisions
  - findings.first_seen_document_id cascades: deleting an old version can delete findings on newer ones
  - Whether audit logs survive user deletion
  - Whether LLM cost records survive document deletion
  - Evidence is stored twice (findings.evidence JSON and finding_evidence table)

Code to change
  - Routes and main.py import DEMO_USERS directly
  - progress and job status routes read demo state directly (get_state)
  - Real services must enforce ownership themselves
  - Check contracts cover latest-job and ledger lookups

Cleanup
  - Remove unused csrf_protect (it never reads the form field) and unused imports
  - Confirm pytest, httpx, pytest-asyncio and ruff are in requirements-dev.txt

B1 PLAN: DATABASE AND REAL PROJECTS
-----------------------------------
1. Decide ID type and model changes; regenerate or add a migration
2. Create app/repositories for users and projects
3. Seed Alice and Bob in the database; update session decoding to match the ID type
4. Implement the real ProjectService and register it in ServiceFactory
5. Adapt demo document services, which currently depend on demo projects
6. Test create, list, view, delete and cross-user 404s against a temporary database

REMAINING PHASES
----------------
PART 1: FRONTEND FIRST
  ✅ UI-1 to UI-4
  ✅ UI-5: Review and freeze — UI approved

PART 2: BACKEND
  ⏳ B1: Database and real projects
  ⏳ B2: Upload, storage, parsing, worker (DOCX, job queue, upload validation)
  ⏳ B3: Ledger and rule checks (LLM gateway, MockProvider, stage cache)
  ⏳ B4: Cross-check and verification (verbatim quotes, evals)
  ⏳ B5: Versions and caching
  ⏳ Phase V: Viva coach (deferred until approved)
  ⏳ B6: Google sign-in, hardening, deployment notes

KEY DECISIONS LOGGED
--------------------
- Academic theme: simple/classic, minimal colours, CSS variables, prefers-color-scheme
- Frontend-first with demo data
- Dev-only fake login (2 users) until B6
- No Docker, no TypeScript, no JS framework
- Config offers mock and ollama LLM providers; MockProvider for tests and evals
- Finding cards use badge/severity_badge macros
- All macros imported globally in base.html

BLOCKERS
--------
No known code blockers. B1 waits only on the ID type decision.
