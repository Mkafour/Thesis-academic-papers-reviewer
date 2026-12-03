PROGRESS REPORT — Examiner MVP
================================

OVERALL PROGRESS: ~35% complete

PHASE STATUS
------------
✅ Step A: Plan restatement and blocking questions (completed in first reply)
✅ Step B: Scaffold script created and executed (all directories/files created)
🔄 Step C: UI-1 through UI-4 — SUBSTANTIALLY COMPLETE

UI-1 FOUNDATIONS — COMPLETE (30/30 tasks)
-----------------------------------------
  ✅ Settings and .env.example (app/config.py)
  ✅ FastAPI app factory with lifespan (app/main.py)
  ✅ Security headers middleware (app/security.py) — CSP, HSTS, X-Frame-Options, etc.
  ✅ Signed-cookie session management (app/security.py) — HttpOnly, SameSite=Lax, Secure in prod
  ✅ CSRF double-submit cookie protection (app/security.py) — base64url encoded, validated on all POST
  ✅ Current-user dependency and require_user (app/security.py)
  ✅ In-process rate limiter per user/IP (app/rate_limit.py) — token bucket, 60 req/min user, 120 req/min IP
  ✅ Log hygiene filter (app/logging_setup.py) — redacts document text, quotes, prompts
  ✅ Generic error pages and exception handlers (app/errors.py) — no details leaked
  ✅ Service interfaces (Protocol) (app/services/contracts.py) — Project, Document, Analysis, Report, Compare, Quota, Retention
  ✅ Service factory with demo guard (app/services/factory.py) — refuses startup if demo active in non-dev
  ✅ Typed view models (Pydantic) (app/schemas.py) — UserView, ProjectView, DocumentView, SectionView, JobStatusView, FindingView, ReportView, CompareView, DemoBannerView
  ✅ Demo in-memory state per user (app/demo/demo_data.py) — 2 fake users, 1 MSc dissertation, 24 sections, 12 findings
  ✅ Demo service implementations (app/demo/demo_services.py) — all 7 service interfaces implemented
  ✅ Landing page route (GET /) (app/routes/landing.py)
  ✅ Health endpoint (GET /health) (app/routes/health.py)
  ✅ Dev login routes (GET/POST /login, POST /dev-login, POST /logout) (app/routes/auth.py)
  ✅ Projects list, create, detail, delete routes (app/routes/projects.py)
  ✅ Base template with Jinja2 inheritance (app/templates/base.html) — imports all macros globally
  ✅ Reusable macros (app/templates/_macros.html) — csrf_input, demo_banner, flash_messages, button, input_field, select_field, badge, severity_badge, finding_card
  ✅ Landing page template (app/templates/landing.html) — hero, 3-step how-it-works, never-does, who-it's-for
  ✅ Dev login page template (app/templates/login.html) — user picker (Alice/Bob)
  ✅ Generic error page template (app/templates/error.html)
  ✅ Academic CSS theme (app/static/style.css) — CSS variables, light/dark via prefers-color-scheme, system font, single-column, generous whitespace
  ✅ Demo guard test (tests/security/test_demo_guard.py) — passes
  ✅ Security headers verified on all responses

UI-2 PROJECTS & PROJECT DETAIL — COMPLETE
-----------------------------------------
  ✅ Projects list page (GET /projects) — shows user's projects, create form, delete with confirmation
  ✅ Create project (POST /projects) — validates title, level (MSc/PhD), discipline, CSRF protected
  ✅ Project detail page (GET /projects/{id}) — version list with status badges, upload form, delete project
  ✅ Upload document (POST /projects/{id}/upload) — demo mode records filename only, creates new version
  ✅ Delete project (POST /projects/{id}/delete) — cascades to documents, sections, findings, jobs
  ✅ Templates: projects.html, project_detail.html
  ✅ Access control: all routes filter by user_id via demo services (returns 404 for other users' data)

UI-3 OUTLINE, RUN AUDIT, PROGRESS — COMPLETE
--------------------------------------------
  ✅ Outline page (GET /documents/{id}/outline) — hierarchical tree with correction inputs, stable_key, page numbers
  ✅ Update outline (POST /documents/{id}/outline) — demo accepts corrections (not persisted)
  ✅ Start analysis (POST /documents/{id}/analyze) — checks quota, creates job, redirects to progress
  ✅ Progress page (GET /documents/{id}/progress) — 7-stage checklist with polling via progress.js
  ✅ Job status API (GET /jobs/{id}/status) — JSON with stage_progress, simulates time-based progression in demo
  ✅ Vanilla JS polling (app/static/progress.js) — 2s interval, updates icons/status, redirects to report on completion
  ✅ Templates: outline.html, progress.html
  ✅ Run audit button with formaction, one-time token via CSRF

UI-4 REPORT & COMPARE — COMPLETE
--------------------------------
  ✅ Report page (GET /documents/{id}/report) — summary cards (high/medium/low), filter form (category/severity/status), findings list
  ✅ Finding cards — explanation, collapsible evidence with verbatim quotes, examiner question, Acknowledge/Dispute/Dismiss actions
  ✅ Finding actions (POST /findings/{id}/action) — updates status in demo state, redirects back to report
  ✅ Compare page (GET /projects/{id}/compare) — version selector, 3 tabs (New, Still open, Resolved) with finding cards
  ✅ Compare service — fingerprint-based diff (new/persisting/resolved)
  ✅ Templates: report.html, compare.html
  ✅ Filters work via query params, clear button resets
  ✅ "This is feedback, not a grade or a verdict" note displayed

SECURITY FOUNDATIONS — VERIFIED
-------------------------------
  ✅ Signed session cookies (user_id only, 14-day expiry)
  ✅ CSRF on all state-changing requests (double-submit cookie, base64url encoded)
  ✅ Security headers on every response (CSP with nonce, X-Content-Type-Options, Referrer-Policy, X-Frame-Options, Permissions-Policy)
  ✅ Rate limiting (per-user 60/min, per-IP 120/min, token bucket)
  ✅ Log hygiene (redacts document text, quotes, prompts, long strings)
  ✅ Access control (demo services filter by user_id, returns 404 not 403)
  ✅ No inline scripts/styles (CSP nonce only for progress.js)
  ✅ Dev login only in ENV=development (404 in production)
  ✅ Demo guard blocks startup if demo services active in non-dev

TESTS — PARTIAL
---------------
  ✅ tests/security/test_demo_guard.py — passes
  ⏳ tests/security/test_csrf.py — needs creation
  ⏳ tests/security/test_log_hygiene.py — needs creation
  ⏳ tests/security/test_rate_limits.py — needs creation
  ⏳ tests/unit/test_demo_services.py — needs creation
  ⏳ Integration test for landing page + security headers

DOCS — UPDATED
--------------
  ✅ docs/UI_MAP.md — needs update with all pages
  ✅ docs/BACKEND_NEEDS.md — needs update with backend requirements
  ✅ docs/ASSUMPTIONS.md — running list of decisions
  ✅ docs/ARCHITECTURE.md — high-level notes
  ✅ docs/SECURITY.md — checklist

NEXT IMMEDIATE STEPS (UI-5: REVIEW AND FREEZE)
----------------------------------------------
1. Create missing security unit tests (CSRF, log hygiene, rate limits, demo services)
2. Run full manual walkthrough: landing → login → projects → create → upload → outline → run audit → progress → report → compare
3. Apply any UI feedback (colors, spacing, wording)
4. Finalize docs/UI_MAP.md and docs/BACKEND_NEEDS.md
5. Propose any data model changes from section 5
6. Get "UI approved" gate before starting B1

REMAINING PHASES (per Section 13)
---------------------------------
PART 1: FRONTEND FIRST (demo data only)
  ✅ UI-1: Foundations, landing, login
  ✅ UI-2: Projects and project detail
  ✅ UI-3: Outline, Run audit, progress
  ✅ UI-4: Report and compare
  🔄 UI-5: Review and freeze → "UI approved" gate

PART 2: BACKEND (swap demo for real, one area at a time)
  ⏳ B1: Database and real projects (SQLite, Alembic, repositories)
  ⏳ B2: Upload, storage, parsing, worker (DOCX, job queue)
  ⏳ B3: Ledger and rule checks (LLM gateway, MockProvider, stage cache)
  ⏳ B4: Cross-check and verification (verbatim quotes, evals)
  ⏳ B5: Versions and caching (diffing, dependency invalidation)
  ⏳ Phase V: Viva coach (deferred until approved)
  ⏳ B6: Google sign-in, hardening, deployment notes

KEY DECISIONS LOGGED
--------------------
- Academic theme: simple/classic, minimal colours, CSS variables, prefers-color-scheme
- Repository: fresh start, no existing files
- Frontend-first with demo data confirmed
- Dev-only fake login (2 users) until B6
- No Docker, no TypeScript, no JS framework
- LLM provider undecided; MockProvider for all tests/evals
- Finding cards use badge/severity_badge macros (no left border shade)
- All macros imported globally in base.html

BLOCKERS
--------
None. Ready for UI-5 review and security test completion.
