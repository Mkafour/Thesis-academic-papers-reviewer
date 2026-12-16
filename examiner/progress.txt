PROGRESS REPORT — Examiner MVP
================================
Updated: 16 December 2026

OVERALL PROGRESS: ~85% complete (estimate; UI, B1-B4 and most of B5 done and tested end-to-end
on real local-LLM runs; only B6 auth/hardening and a couple of optional features remain)

PHASE STATUS
------------
✅ Step A: Plan restatement and blocking questions
✅ Step B: Scaffold script created and executed
✅ Step C: UI-1 through UI-5 complete and tested; UI approved
✅ B1: Database and real projects — complete
✅ B2: Upload, storage, parsing, worker (DOCX only, no PDF — decision below) — complete
✅ B3: Ledger extraction, LLM gateway (Ollama, local, CPU-only), rule checks — complete, run
     end to end on real ~100-page dissertations (~20-25 min per full audit on local hardware)
✅ B4: Cross-check and verification (verbatim quote matching, absence findings) — complete
⏳ B5: Versions and caching — version chaining + safe eviction done (see below); cross-version
     finding history (resolved/persisting/new) agreed, not yet built
⏳ B6: Real auth (Google OAuth), session timeouts, admin accounts — NOT STARTED, explicitly
     saved for last; still only the dev-only fake login exists (2 hardcoded users)
⏳ Observability/admin page — agreed, not yet built (needs the B6 admin-gating decision, see
     OPEN DECISIONS below)
⏳ Docs (ARCHITECTURE.md, SECURITY.md, ASSUMPTIONS.md, BACKEND_NEEDS.md, UI_MAP.md) — stale,
     being brought current alongside this file

UI-1 FOUNDATIONS — COMPLETE
---------------------------
  ✅ Settings and .env.example (app/config.py) — setting names are UPPERCASE
  ✅ FastAPI app factory with lifespan (app/main.py)
  ✅ Security headers middleware (app/security.py) — CSP with per-request nonce, nosniff,
     Referrer-Policy, X-Frame-Options, Permissions-Policy
  ⏳ HSTS — still not set by the middleware (add in B6)
  ✅ Signed-cookie session management — HttpOnly, SameSite=Lax, Secure outside development
  ✅ CSRF double-submit cookie — signed token, bound to the session cookie
  ✅ Current-user dependency and require_user
  ✅ In-process rate limiter per user/IP (app/rate_limit.py)
  ✅ Log hygiene filter (app/logging_setup.py)
  ✅ Generic error pages and exception handlers (app/errors.py)
  ✅ Service interfaces (app/services/contracts.py) — 7 Protocols, @runtime_checkable
  ✅ Service factory with demo guard, now AREA-SCOPED (app/services/factory.py) — see
     DEMO BANNER FIX below; project, document, report and quota areas are real, analysis,
     compare and retention remain demo (dormant, never called in the live app except compare)
  ✅ Typed view models (app/schemas.py)
  ✅ Demo in-memory state per user (app/demo/demo_data.py)
  ✅ Demo service implementations (app/demo/demo_services.py)
  ✅ Landing, health, login and logout routes
  ✅ Projects list, create, detail, delete routes
  ✅ Templates, macros and academic CSS theme

UI-2 PROJECTS & PROJECT DETAIL — COMPLETE
-----------------------------------------
  ✅ GET /projects, POST /projects
  ✅ GET /projects/{id} — version list, upload form, delete
  ✅ POST /projects/{id}/upload — real parsing, ownership-checked, real quota-checked
  ✅ POST /projects/{id}/delete — now also unlinks every version's file from disk (was leaking
     storage before this session's eviction redesign)
  ✅ Upload-error popup is now a TRUE modal (was `<dialog open>`, which only faked a dimmed
     backdrop via box-shadow — no focus trap, no Escape-to-close, background stayed
     interactive). Now opens via .showModal() through a CSP-nonce'd script, with a red
     error icon added above the title.

UI-3 OUTLINE, RUN AUDIT, PROGRESS — COMPLETE
--------------------------------------------
  ✅ GET /documents/{id}/outline
  ✅ POST /documents/{id}/outline — persisted, ownership-checked
  ✅ POST /documents/{id}/analyze — REAL audit-run quota now enforced (was always-True demo;
     see QUOTAS below), ownership-checked
  ✅ GET /documents/{id}/progress — real job status; real ETA computed from the job's own
     measured pace (elapsed / sections-done * sections-remaining), shown only while RUNNING
  ✅ GET /jobs/{id}/status — real job state
  ✅ Vanilla JS polling (app/static/progress.js) — rewritten CSP-safe (see PROGRESS PAGE FIX)
  ✅ GET /documents/{id}/ledger — verified working

UI-4 REPORT & COMPARE — COMPLETE
--------------------------------
  ✅ GET /documents/{id}/report — summary, filters, finding cards; "study at a glance" box
     now caps each list (objectives/questions/findings/limitations) to 3 items with a
     "+N more" note and a "Read more — see everything the audit understood" link to the
     ledger page
  ✅ POST /findings/{id}/action — acknowledge, dispute, dismiss
  ✅ GET /projects/{id}/compare — New, Still open, Resolved (fingerprint-based diff) —
     this is the per-field compare view; cross-version FINDING history (see below) is a
     separate, not-yet-built feature for the report page itself
  ✅ Fingerprint-based diff

B1 — DATABASE AND REAL SERVICES — COMPLETE
-------------------------------------------
  ✅ UUID string IDs throughout
  ✅ Repositories for users, projects, documents
  ✅ RealProjectService, RealDocumentService, RealReportService wired in (app/services/wiring.py)
  ✅ No Alembic migrations in use despite alembic being pinned in requirements.txt — schema is
     created via Base.metadata.create_all(engine) at startup (app/db.py); confirmed safe for
     SQLite-only, single-file deployment. NOTE: a running server process does not pick up new
     model classes automatically — after adding a model, run
     `python -c "from app.db import engine; from app.models import Base; Base.metadata.create_all(engine)"`
     and restart.

B2 — UPLOAD, STORAGE, PARSING, WORKER — COMPLETE
--------------------------------------------------
  ✅ DOCX-only, by firm decision (see KEY DECISIONS)
  ✅ app/docx_parser.py — heading levels, paragraph + table-cell text, defusedxml-hardened
     zip/XML parsing, paragraphs joined with "\n\n" (preserves caption-style standalone lines)
  ✅ Upload validation: not-docx, too-large, macro-enabled, empty, unsafe archive, zip bomb,
     unsafe XML, quota, other — all with a user-facing walkthrough
  ✅ Background job worker (app/pipeline/worker.py) — Stage/StageContext, claim/heartbeat/retry,
     per-document job history
  ✅ VERSION HANDLING — fully redesigned this phase (previously just chained versions with no
     cleanup, which would accumulate storage forever):
       - Upload no longer deletes anything (avoids destroying a good version if a bad
         re-upload is still being validated)
       - On a SUCCESSFUL parse only, the oldest version(s) beyond the last 2 for that project
         are evicted (DB row cascade-deletes its sections/ledger items/findings/jobs, plus its
         file unlinked from disk). A parse that FAILS evicts nothing.
       - A new append-only `UploadEvent` table (one row per successful upload, never deleted)
         is what the daily upload quota counts from — so replacing or evicting a document can
         never be used to dodge the quota. DAILY_UPLOAD_QUOTA lowered from 20 to 3/day/user
         (pairs naturally with "keep last 2 versions").
       - Deleting a whole project now also unlinks every version's file from disk (was leaking
         storage before).

B3 — LEDGER EXTRACTION AND RULE CHECKS — COMPLETE, TUNED THIS SESSION
-----------------------------------------------------------------------
  ✅ LLM gateway (app/llm/gateway.py), OllamaProvider (local, CPU-only, model qwen3.5:9b — this
     is a hard, non-negotiable constraint, no GPU available) and MockProvider for tests
  ✅ Structured-output-only extraction: the model returns sentence numbers + a kind label; the
     app copies the exact sentence itself — nothing the model writes is ever stored verbatim
     (the project's core anti-hallucination mechanism, reused everywhere since)
  ✅ Ledger extraction bumped to v2 this session:
       - Section-role gating: a chunk's section title narrows which of the 13 ledger kinds are
         asked for (e.g. a methodology section is not asked about findings), cutting noise
       - Near-duplicate restatement detection across chunks (word-overlap threshold, tuned
         from min_shared=5 to 6 after a false-positive on short test sentences)
       - Implausible-spike cap: max 15 items per kind per document
  ✅ Rule checks (app/pipeline/rules.py) — citation analysis, certainty-language checks,
     sample-size consistency, absence findings (no objectives, no limitations, etc.)
     `questions_outnumber_findings` tightened to require a real 2x imbalance, not just any
     shortfall
  ✅ Full pipeline run end to end on real ~100-page dissertations via Ollama; ETA can spike on
     a single slow chunk on shared local CPU — confirmed expected noise, not a bug

B4 — CROSS-CHECK, VERIFICATION, NEW "ARGUMENT" CHECK — COMPLETE, EXTENDED THIS SESSION
------------------------------------------------------------------------------------------
  ✅ CrossCheckStage, VerifyStage, AssembleReportStage (app/pipeline/audit_checks.py)
  ✅ Deterministic consistency_rules (e.g. conflicting sample sizes) — unchanged
  ✅ verify_findings drops any evidence quote not found verbatim in its section, and drops the
     whole finding unless its type is in ABSENCE_TYPES
  ✅ dedupe_findings (fingerprint-based) on re-run
  ✅ NEW this session — objectives/research-questions vs. findings/claims "argument" check:
       - One narrow, cached LLM call per stated objective/research question, comparing it only
         against the document's OWN reported findings/claims (never raw document text)
       - The model returns ONLY a categorical verdict (addressed / not_addressed / cannot_tell)
         plus which items matched — it never writes the explanation; the app assembles that
         from the real quotes, same anti-hallucination discipline as ledger extraction
       - Only `not_addressed` verdicts become individual findings (category "argument",
         confidence capped ≤0.6, severity capped at "medium" — never "high")
       - `cannot_tell` verdicts roll up into ONE meta-finding only when they reach at least
         half the objectives (ceiling, not floor — a real off-by-one was caught and fixed by
         writing the test for it: 1 of 3 must NOT roll up, 2 of 3 must)
       - Evidence entries carry a "role" key (objective / finding_checked) for a possible future
         template label tweak (not yet applied to _macros.html — cosmetic, deferred)
       - Fully covered by new unit tests (not_addressed/addressed/cannot_tell/roll-up
         threshold/caching/no-objectives-skips-the-LLM-entirely)
  ❌ NOT building: methodology-vs-alternative argumentation ("why X is better than Y") — this
     would require the model to supply outside knowledge not in the student's own document,
     breaking the project's grounded-only safety property, and risks writing the student's
     justification for them. Confirmed by the user: "no ai should not argue." If built later,
     it must take the form of a grounded examiner_question about the student's OWN chosen
     method's known trade-offs — never a comparative argument.
  ❌ NOT building: caption/table structural checks (figure/table numbering, in-text references
     resolving to real captioned items) — was fully designed (regex over paragraph-joined
     section text) but the user decided the effort wasn't worth it and dropped it; no code was
     written.
  ❌ NOT building: image/chart CONTENT analysis (what a chart shows, whether it supports a
     claim) — no vision-capable local model available, would likely double runtime on
     CPU-only hardware, and there is no equivalent of verbatim-quote verification for image
     content. Caption/number structural checks (dropped above, for different reasons) would
     have been the only planned non-text extension; the user is comfortable with photo/diagram
     detail staying out of scope for now.

QUOTAS — NOW FULLY REAL (both halves fixed this session)
-----------------------------------------------------------
  ✅ Upload quota: DAILY_UPLOAD_QUOTA = 3/day/user (lowered from 20), counted from the
     append-only UploadEvent table
  ✅ Audit-run ("Analyse" button) quota: DAILY_AUDIT_QUOTA = 5/day/user, now actually enforced
     via a new RealQuotaService + append-only AuditEvent table (was DemoQuotaService, which
     always returned True — unlimited audits were possible before this fix)

DEMO BANNER — TWO SEPARATE BUGS FOUND AND FIXED
---------------------------------------------------
  Bug 1: ServiceFactory.demo_banner_active() checked ALL areas globally — visiting any one
  still-demo route (e.g. the old fake Analyse-quota check) would make the banner show on every
  page for the rest of the server process's life, even pages that never touch that area.
  Fixed: demo_banner_active(areas=...) now takes an optional scope; each route passes only its
  own relevant areas.
  Bug 2 (found only because the user supplied base.html/_macros.html directly): a middleware in
  app/main.py set request.state.demo_banner from the UNSCOPED global check BEFORE the route ran,
  silently overriding every route's correctly-scoped value, since base.html actually renders
  request.state.demo_banner, not the per-route template variable. Fixed: each route now also
  sets request.state.demo_banner after computing its scoped value.

PROGRESS PAGE — ROOT CAUSE WAS A CSP VIOLATION, NOT A CACHE OR TEMPLATE BUG
--------------------------------------------------------------------------------
  All page states (queued/running/completed/failed) appeared to render simultaneously. Two
  earlier hypotheses (stale cache, a copy-paste artifact) were wrong. The real cause, confirmed
  from the browser's own console: the app's CSP (style-src 'self', nonce-gated script-src) was
  silently blocking every inline style="..." AND the entire inline polling <script> block —
  meaning the polling JS had never run. Fixed: progress.html now uses conditional CSS classes
  (.hidden, stepped .pct-0 … .pct-100 fill classes) instead of inline styles, and both <script>
  tags carry the per-request CSP nonce. Confirmed working in the browser.

DATABASE
--------
  ✅ app/db.py and app/models.py
  ✅ New tables this session: UploadEvent, AuditEvent (both append-only logs, never deleted,
     used only for quota counting)
  ⏳ Narrow VARCHAR columns (e.g. level) should be widened before any future Postgres migration
  ⏳ Alembic is pinned in requirements.txt but unused — create_all() is the real mechanism;
     decide whether to keep Alembic listed or drop it

TESTS — 339 PASSING (last confirmed run, this session)
-----------------------------------------------------------
  All suites green, including: security (CSRF, access control, post ownership, rate limits,
  upload route, demo guard, log hygiene), unit (ledger extraction incl. v2 tuning, audit
  stages incl. the new argument cross-check, parsing/eviction, real document service, real
  quota service, rules, chunking, landing CTA, pipeline stages).
  One investigated false alarm this session: 4 chunking tests failed in a full run shortly
  after a git stash/pop cycle; confirmed to be stale __pycache__ bytecode, not a real bug
  (clearing __pycache__ and re-running gave 330/330, before this session's new tests were added).

OPEN DECISIONS — NEEDED BEFORE/DURING THE NEXT STEPS
---------------------------------------------------------
  1. Admin access control for the new observability page (not yet built): recommended design
     is "logged-in, provider-verified email checked against a server-side ADMIN_EMAILS setting
     on every request" — nothing in any request body/form ever carries an is-admin field, so
     there is nothing for a tampered request (e.g. via Burp Suite) to flip. Confirmed with the
     user as the intended approach.
  2. Account creation/admin-provisioned users (part of B6, discussed ahead of schedule this
     session): recommended design is Google OAuth as the only sign-in for ordinary users
     (no passwords for the app to store or reset — Google owns that risk), plus an admin
     "invite by email" flow using a signed, single-use, time-limited link (same family of
     primitive as the existing flash-cookie mechanism) rather than a system-generated password
     with a forced reset (a weaker pattern: a temporary password has to travel somewhere,
     usually email, which is not guaranteed private). Not yet decided for certain — the user
     is weighing this against wanting more flexibility/avoiding locking out non-Google users;
     to be finalised when B6 itself starts.
  3. Google Cloud OAuth client (client ID + secret) — not yet confirmed whether the user already
     has one set up. Needed before any B6 code is written.

NEXT IMMEDIATE STEPS (AGREED ORDER)
----------------------------------------
  1. Update docs (this file, plus ARCHITECTURE.md, SECURITY.md, ASSUMPTIONS.md) — IN PROGRESS
  2. Cross-version finding history: on the report page, when a previous kept version exists,
     show which finding TYPES were resolved since last time / are still open / are new —
     computed live from the two most recent versions' Finding rows (no new table, no
     migration, since the "keep last 2 versions" eviction policy already guarantees a
     comparison point exists). NOT YET BUILT.
  3. Observability/admin page: job failure rates and LLM call latency/token stats, gated by
     the ADMIN_EMAILS check above. NOT YET BUILT.
  4. B6 — Google OAuth sign-in (replacing dev_login), session idle timeout (~2h) + max session
     length (~12h), sign-out, admin invite flow. Deliberately saved for LAST. NOT STARTED.

KEY DECISIONS LOGGED
--------------------
  - DOCX only, never PDF, by firm decision: PDF parsing is both a materially larger/more
    historically vulnerable attack surface (same reasoning that justifies defusedxml for
    DOCX's own zip+XML), and, more decisively, PDF has no native heading/style structure
    equivalent to DOCX, so even a perfectly safe PDF→DOCX conversion would not produce usable
    section structure for the pipeline. No PDF support and no PDF converter will be built.
  - LLM runs entirely locally via Ollama, CPU-only, single model (qwen3.5:9b) — non-negotiable
    hardware constraint; a full ledger-extraction pass on ~100 pages takes ~20-25 minutes, with
    normal per-chunk timing variance (not a bug).
  - "No AI argumentation" principle: the AI must never construct persuasive or comparative
    arguments not grounded in the student's own document. Confirmed explicitly by the user.
  - Academic theme: simple/classic, minimal colours, CSS variables, prefers-color-scheme
  - No Docker, no TypeScript, no JS framework
  - Config offers mock and ollama LLM providers; MockProvider for tests
  - All macros imported globally in base.html
  - Working method: one phase/step at a time, each gated by passing tests; patches delivered
    as atomic, idempotent Python scripts with assert anchors, pasted directly into the user's
    terminal (the user runs every command manually and pastes back output)

BLOCKERS
--------
  None code-level. B6 waits on: (a) confirming a Google Cloud OAuth client exists, (b) the
  account-provisioning design decision above. The observability page waits only on confirming
  the ADMIN_EMAILS approach (recommended, not yet formally confirmed in writing by the user).
