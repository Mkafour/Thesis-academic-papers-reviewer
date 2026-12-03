# PROGRESS — Examiner MVP
## Checklist of phases and steps: done, current, next

---

## PART 1: FRONTEND FIRST (demo data only)

### UI-1 Foundations, landing and login — ✅ DONE
- Settings, .env.example, FastAPI app factory, security headers, signed-cookie sessions, CSRF, rate limiter, log hygiene, error pages, service contracts, demo guard, view models, demo data/services, base template, macros, CSS theme
- Landing page, dev login, health endpoint

### UI-2 Projects and project detail — ✅ DONE
- Projects list, create, detail, delete
- Upload document (demo), version list

### UI-3 Outline, Run audit and progress — ✅ DONE
- Outline page with correction fields
- Start analysis (one-time token), progress page with polling
- Job status API, progress.js

### UI-4 Report and compare — ✅ DONE
- Report page with summary, filters, finding cards, actions
- Compare versions (new/persisting/resolved)

### UI-5 Review and freeze — 🔄 CURRENT

#### UI-5 Step 1: Security tests + CSRF/CSP fixes — ✅ DONE
- Changed CSRF from double-submit cookie to session-bound token (stored in signed session cookie)
- Removed CSP nonce for static progress.js
- Created 4 missing security tests:
  - `tests/security/test_csrf.py` — session-bound token validation
  - `tests/security/test_log_hygiene.py` — log redaction verification
  - `tests/security/test_rate_limits.py` — per-user/IP rate limiting
  - `tests/security/test_demo_services.py` — contract compliance, no suggested_text, realism, isolation
- Updated `docs/ASSUMPTIONS.md` with CSRF and CSP decisions

#### UI-5 Step 2: New demo UI pieces — ✅ DONE
- **Ledger page** (`GET /documents/{id}/ledger`) — spine + ledger items grouped by kind, section links
- **Landing page** — "What it can't see yet" note (images, charts, embedded objects not analysed)
- **Outline page** — Link to Ledger page
- **Progress page** — Queued state (position, estimated wait, 10s polling), "Section X of Y" during running, not-enough-text failure state
- **Report page** — Image/equation counts, "Images, charts and embedded objects are not analysed" disclaimer, "This is feedback, not a grade or a verdict"
- **Capacity/active-job-limit** — Handled via existing error.html (no new file)
- **progress.js** — Handles queued state (10s polling), section progress updates
- **Documentation updated**: `docs/UI_MAP.md`, `docs/BACKEND_NEEDS.md`

#### UI-5 Step 3: Full manual walkthrough — ⏳ NEXT
- Landing → login → projects → create → upload → outline → ledger → run audit → progress (queued → running) → report → compare
- Apply UI feedback

#### UI-5 Step 4: Finalize docs & propose data model changes — ⏳ PENDING
- Finalize `docs/UI_MAP.md`, `docs/BACKEND_NEEDS.md`
- Propose any data model changes from Section 5

**Gate: "UI approved" — no backend work starts before this**

---

## PART 2: BACKEND (swap demo for real, one area at a time)

### B1 Database and real projects — ⏳ PENDING
- SQLite setup with pragmas (foreign_keys=ON, WAL, busy_timeout)
- Alembic baseline migration
- Models from BACKEND_NEEDS.md
- Repositories with ownership filtering
- Real users (dev login creates/loads DB users)
- Real ProjectService, DocumentService
- Cross-user tests (404) pass

### B2 Upload, storage, parsing, worker — ⏳ PENDING
- Full upload validation (magic bytes, size limits, macro rejection)
- Local storage (STORAGE_DIR, UUID names)
- Job table + worker loop with heartbeat
- Stale-job reclaim
- MAX_QUEUE_LENGTH, MAX_ACTIVE_JOBS_PER_USER
- Queue position/estimate in status JSON
- DOCX parsing + segmentation in worker
- Image/equation counting, text-minimum check
- ~100-page fixture
- Real outline and corrections

### B3 Ledger, spine, rule checks, local LLM — ⏳ PENDING
- LLM gateway, MockProvider, OllamaProvider (qwen2.5:7b)
- Ledger extraction with section splitting/merging
- Spine assembly
- Figure references check
- Stage cache
- Performance rules (Section 8)
- Real ledger page, preliminary report
- Evals on 2+ candidate models, precision/recall per finding type

### B4 Cross-check and verification — ⏳ PENDING
- Cross-check with spine + ledger-linked sections
- Verbatim verification (drop unverifiable)
- Full report with real findings
- Real finding actions
- Evals re-run, larger model for mid tier

### B5 Versions and caching — ⏳ PENDING
- Diffing by section hash
- Dependency-aware caching
- Real compare (new/persisting/resolved)

### Phase V: Viva coach — ⏳ DEFERRED
- UI first with demo data, then real
- Questions from findings + ledger
- Bounded follow-up loop, rubric grading, debrief

### B6 Sign-in, hardening, capacity — ⏳ PENDING
- Google OAuth with ALLOWED_EMAILS
- Remove demo services from production paths
- Load test (evals/load_test.py)
- SQLite backup notes, monitoring notes
- Hardening, evals review, deployment notes

---

## CURRENT STATE
**Phase**: UI-5 Step 3 (Manual walkthrough)
**Next action**: Run the app and perform full manual walkthrough
**Command**: `cd examiner && uvicorn app.main:app --reload`
**URL**: http://127.0.0.1:8000

---

## DECISIONS LOGGED (in docs/ASSUMPTIONS.md)
1. CSRF: Session-bound token (not double-submit) — brief requirement
2. CSP: No nonce for static files — brief requirement
3. Demo data: Business/Management MSc dissertation, 12 findings, 18 ledger items, spine
4. All security tests must pass before "verified"
5. Frontend-first with demo data; backend swapped one area at a time
