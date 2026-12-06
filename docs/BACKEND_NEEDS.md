# What Each Approved UI Page Needs from the Backend

## Landing Page (GET /)
- No backend data needed
- Static content only

## Dev Login (GET/POST /login, POST /dev-login)
- **POST /dev-login**: Accept user_id (alice/bob), create signed session cookie
- Session: user_id only, 14-day expiry, HttpOnly, SameSite=Lax, Secure in prod
- **Dev only**: Route not registered unless ENV=development

## Projects List (GET /projects)
- **ProjectService.list_projects()** → List[ProjectView]
  - ProjectView: id, title, level, discipline, document_count, latest_version, latest_status, created_at, updated_at
- **ProjectService.create_project(ProjectCreate)** → ProjectView
  - ProjectCreate: title, level (MSc|PhD), discipline
- CSRF protection on POST

## Project Detail (GET /projects/{id})
- **ProjectService.get_project(id)** → ProjectDetailView
  - ProjectDetailView: id, title, level, discipline, versions[], created_at, updated_at
  - Version: id, version_no, status, created_at, completed_at, text_char_count
- **DocumentService.create_document_from_upload()** (demo) → DocumentView
  - Accepts .docx, validates size, records filename only in demo
- **ProjectService.delete_project(id)** → bool
- CSRF protection on POST

## Outline (GET /documents/{id}/outline)
- **DocumentService.get_outline(id)** → OutlineView
  - OutlineView: document_id, document_title, sections[]
  - SectionView: id, parent_id, kind, title, order, stable_key, page_start, page_end, has_text
- **DocumentService.update_outline(id, corrections)** → OutlineView
  - Corrections: [{section_id, title}]
  - Demo: not persisted

## Ledger (GET /documents/{id}/ledger) — NEW
- **DocumentService.get_ledger(id)** → LedgerView
  - LedgerView: document_id, spine, items_by_kind
  - SpineView: objectives[], research_questions[], hypotheses[], design?, sampling?, sample_size?, analysis_method?, key_findings[], key_claims[], recommendations[], theories[], limitations[]
  - LedgerItemView: id, kind, label, normalised_value, section_id, extractor_version
  - items_by_kind: Dict[kind, List[LedgerItemView]] for all 13 LedgerKind values
- Read-only, owner-only (404 for others)

## Start Analysis (POST /documents/{id}/analyze)
- **DocumentService.analyze(id, AnalyzeRequest)** → JobStatusView
  - AnalyzeRequest: prompt_version?
  - Checks: daily quota, MAX_ACTIVE_JOBS_PER_USER, MAX_QUEUE_LENGTH
  - Creates Job (status=queued), returns JobStatusView
  - On capacity exceeded: return None (route shows capacity page)

## Progress (GET /documents/{id}/progress)
- **DocumentService.get_progress(id)** → JobStatusView
  - JobStatusView: id, status, stage_progress{}, section_progress_current, section_progress_total, queue_position?, estimated_wait_seconds?, error_code?
  - Polls GET /jobs/{id}/status via progress.js (2s interval)

## Job Status API (GET /jobs/{id}/status)
- **DocumentService.get_job_status(id)** → JobStatusView
  - Owner-only (404 for others)
  - Simulates time-based progression in demo
  - Real: worker updates stage_progress, section_progress, heartbeat

## Report (GET /documents/{id}/report)
- **DocumentService.get_report(id)** → Dict
  - summary: {high: int, medium: int, low: int}
  - findings: [FindingView]
  - FindingView: id, category, type, severity, confidence, status, explanation, evidence[{section_id, quote}], examiner_question, user_note?
  - Filters via query params: category, severity, status

## Finding Action (POST /findings/{id}/action)
- **FindingService.update_status(id, status, user_note?)** → FindingView
  - status: acknowledged|disputed|dismissed
  - Redirects back to report

## Compare (GET /projects/{id}/compare?from=&to=)
- **CompareService.compare_versions(project_id, from_version, to_version)** → CompareView
  - CompareView: project_id, from_version, to_version, new_findings[], persisting_findings[], resolved_findings[]
  - Fingerprint-based diff (sha256(type + sorted quotes))

## Capacity Page
- Shown when quota/capacity exceeded on "Run audit"
- Uses existing error.html template with message: "We're at capacity, please try again later" or "You already have an audit running"

## Data Model Requirements (from §5)
All models in app/models.py with:
- Ownership filtering on every query (owner_id)
- Cascading deletes: Project → Documents → Sections/Ledger/Findings/Jobs
- Finding fingerprint for cross-version tracking
- Stage cache keyed by (stage_name, stage_version, input_hash, prompt_version, model)
- LLM calls table: NEVER stores prompts, document text, or model output
- SQLite pragmas: foreign_keys=ON, WAL mode, busy_timeout=5000

## Security Requirements (from §6)
- Signed session cookies (user_id only)
- CSRF on all POST (signed token, bound to the session cookie)
- Security headers on every response (CSP, HSTS in prod, etc.)
- Rate limiting (60/min user, 120/min IP)
- Log hygiene (no document text, quotes, prompts in logs)
- Access control: 404 not 403 for cross-user access
- No inline scripts/styles (CSP nonce only for progress.js)
- Dev login only in ENV=development
- Demo guard blocks startup if demo services active in non-dev

## Decisions for B1 (proposed, confirm UUIDs before starting)
- IDs: UUID strings everywhere (models and migration already use them). Routes, session, view models and demo data currently use int and must change.
- Enum mismatches to reconcile: finding categories and document statuses in demo data vs models.
- Cascades: Project -> Documents -> Sections, Ledger, Findings, Jobs. Confirm and test delete.
- Evidence is stored twice (finding_evidence and view model): keep finding_evidence as the single source.
- Routes import DEMO_USERS and get_state directly: move behind services.
- Real services must enforce ownership themselves (404 for other users).
- Remove unused csrf_protect from security.py.
- Add pytest, httpx, pytest-asyncio and ruff to requirements-dev.txt.
