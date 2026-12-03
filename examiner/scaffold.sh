#!/usr/bin/env bash
# scaffold.sh — creates the exact project skeleton for Examiner MVP
# Run from the repository root: ./scaffold.sh

set -euo pipefail

# Directories
dirs=(
  "examiner/docs"
  "examiner/data"
  "examiner/storage"
  "examiner/migrations/versions"
  "examiner/app"
  "examiner/app/demo"
  "examiner/app/repositories"
  "examiner/app/routes"
  "examiner/app/services"
  "examiner/app/parsing"
  "examiner/app/pipeline"
  "examiner/app/checks"
  "examiner/app/llm"
  "examiner/app/llm/providers"
  "examiner/app/prompts"
  "examiner/app/templates"
  "examiner/app/static"
  "examiner/tests/unit"
  "examiner/tests/integration"
  "examiner/tests/security"
  "examiner/tests/fixtures"
  "examiner/evals/cases"
)

for d in "${dirs[@]}"; do
  mkdir -p "$d"
done

# Files with one-line purpose comments
# Root files
cat > examiner/README.md <<'EOF'
# Phase 0: Project overview, setup, run commands, PyCharm run configurations
EOF

cat > examiner/Makefile <<'EOF'
# Phase 0: Common commands (setup, run, worker, test, lint, evals)
EOF

cat > examiner/.gitignore <<'EOF'
# Phase 0: Ignore local env, venv, data, storage, cache, db files
.env
.venv
data/
storage/*
__pycache__/
*.db
*.pyc
.pytest_cache/
.mypy_cache/
.ruff_cache/
.coverage
htmlcov/
dist/
build/
*.egg-info/
EOF

cat > examiner/.env.example <<'EOF'
# Phase 0: Example environment variables (no real secrets)
# APP
ENV=development
SECRET_KEY=change-me-in-production
# DATABASE
DATABASE_URL=sqlite:///data/examiner.db
# STORAGE
STORAGE_DIR=./storage
# UPLOAD LIMITS
MAX_UPLOAD_MB=20
MAX_EXTRACTED_MB=200
MAX_WORDS=120000
# LLM (provider undecided; tiers map to model names via env)
LLM_TIER_SMALL_MODEL=
LLM_TIER_MID_MODEL=
LLM_TIER_LARGE_MODEL=
LLM_KILL_SWITCH=false
# QUOTAS
DAILY_AUDIT_QUOTA=5
DAILY_SPEND_CAP_USD=10.0
# RETENTION
RETENTION_DAYS=365
# GOOGLE OAUTH (B6)
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
ALLOWED_EMAIL_DOMAINS=
EOF

cat > examiner/requirements.txt <<'EOF'
# Phase 0: Pinned production dependencies
fastapi==0.111.0
uvicorn[standard]==0.30.1
jinja2==3.1.4
pydantic==2.7.4
pydantic-settings==2.3.4
python-docx==1.1.0
defusedxml==0.7.1
sqlalchemy==2.0.30
alembic==1.12.1
python-multipart==0.0.9
httpx==0.27.0
email-validator==2.1.0.post1
authlib==1.3.0
EOF

cat > examiner/requirements-dev.txt <<'EOF'
# Phase 0: Pinned development dependencies
pytest==8.2.2
pytest-asyncio==0.23.3
httpx==0.27.0
ruff==0.4.4
mypy==1.10.0
bandit==1.7.8
pip-audit==2.7.0
types-python-docx==0.12.0
EOF

cat > examiner/pyproject.toml <<'EOF'
# Phase 0: Tool config for ruff, mypy, pytest
[tool.ruff]
line-length = 100
target-version = "py312"
select = ["E", "F", "I", "UP", "B", "C4", "SIM", "T20", "ARG", "PTH", "ERA", "PD", "PL", "TRY"]
ignore = ["S101", "TRY003"]
[tool.ruff.format]
quote-style = "double"
indent-style = "space"

[tool.mypy]
python_version = "3.12"
strict = true
warn_return_any = true
warn_unused_configs = true
disallow_untyped_defs = true
disallow_incomplete_defs = true
check_untyped_defs = true
no_implicit_optional = true
show_error_codes = true
namespace_packages = true
exclude = ["migrations", "tests", "evals", "worker.py"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
python_files = ["test_*.py"]
python_classes = ["Test*"]
python_functions = ["test_*"]
addopts = "-v --tb=short"
EOF

cat > examiner/alembic.ini <<'EOF'
# Phase B1: Alembic configuration for SQLite migrations
[alembic]
script_location = migrations
prepend_sys_path = .
version_path_separator = os
sqlalchemy.url = sqlite:///data/examiner.db

[post_write_hooks]
hooks = format
format.type = console_scripts
format.entrypoint = ruff format
EOF

cat > examiner/worker.py <<'EOF'
# Phase B2: Background worker that claims and runs audit jobs
EOF

# Docs
cat > examiner/docs/BRIEF.md <<'EOF'
# Phase 0: This build brief (single source of truth)
EOF

cat > examiner/docs/ASSUMPTIONS.md <<'EOF'
# Phase 0: Running list of decisions, assumptions, open questions
EOF

cat > examiner/docs/ARCHITECTURE.md <<'EOF'
# Phase 0: High-level architecture notes (updated each phase)
EOF

cat > examiner/docs/SECURITY.md <<'EOF'
# Phase 0: Security checklist and threat model (updated each phase)
EOF

cat > examiner/docs/UI_MAP.md <<'EOF'
# Phase 0: Page → URL → purpose → service methods (updated each UI phase)
EOF

cat > examiner/docs/BACKEND_NEEDS.md <<'EOF'
# Phase 0: What each approved UI page needs from the backend (updated each UI phase)
EOF

# Data/storage placeholders
touch examiner/data/.gitkeep
touch examiner/storage/.gitkeep

# Migrations
cat > examiner/migrations/env.py <<'EOF'
# Phase B1: Alembic environment with SQLite pragmas
EOF

cat > examiner/migrations/script.py.mako <<'EOF'
# Phase B1: Alembic migration template
EOF

# App package
cat > examiner/app/__init__.py <<'EOF'
# Phase UI-1: App package root
EOF

cat > examiner/app/main.py <<'EOF'
# Phase UI-1: FastAPI app factory, middleware, headers, route registration
EOF

cat > examiner/app/config.py <<'EOF'
# Phase UI-1: Pydantic settings from environment / .env
EOF

cat > examiner/app/db.py <<'EOF'
# Phase B1: SQLAlchemy engine, session, SQLite pragmas (WAL, FK, busy_timeout)
EOF

cat > examiner/app/models.py <<'EOF'
# Phase B1: All SQLAlchemy ORM models in one file
EOF

cat > examiner/app/schemas.py <<'EOF'
# Phase UI-1: Typed view models (Pydantic) for templates — never ORM objects
EOF

cat > examiner/app/security.py <<'EOF'
# Phase UI-1: Sessions, CSRF, current-user dependency, security headers
EOF

cat > examiner/app/rate_limit.py <<'EOF'
# Phase UI-1: Simple in-process rate limiter per user and per IP
EOF

cat > examiner/app/logging_setup.py <<'EOF'
# Phase UI-1: Log hygiene — never log document text, quotes, or prompts
EOF

cat > examiner/app/errors.py <<'EOF'
# Phase UI-1: Generic error pages and exception handlers
EOF

cat > examiner/app/storage.py <<'EOF'
# Phase B2: Storage interface + local-folder implementation (save, open, delete)
EOF

# Demo
cat > examiner/app/demo/__init__.py <<'EOF'
# Phase UI-1: Demo package root
EOF

cat > examiner/app/demo/demo_data.py <<'EOF'
# Phase UI-1: Fictional Business/Management MSc dissertation data (in-memory)
EOF

cat > examiner/app/demo/demo_services.py <<'EOF'
# Phase UI-1: Demo implementations of all service interfaces
EOF

# Repositories
cat > examiner/app/repositories/__init__.py <<'EOF'
# Phase B1: Repositories package root
EOF

cat > examiner/app/repositories/projects.py <<'EOF'
# Phase B1: Project repository (ownership-filtered queries)
EOF

cat > examiner/app/repositories/documents.py <<'EOF'
# Phase B1: Document repository (ownership-filtered queries)
EOF

cat > examiner/app/repositories/findings.py <<'EOF'
# Phase B1: Finding repository (ownership-filtered queries)
EOF

cat > examiner/app/repositories/jobs.py <<'EOF'
# Phase B1: Job repository (atomic claim, stage progress)
EOF

cat > examiner/app/repositories/cache.py <<'EOF'
# Phase B1: Stage cache repository (cache_key unique)
EOF

# Routes
cat > examiner/app/routes/__init__.py <<'EOF'
# Phase UI-1: Routes package root
EOF

cat > examiner/app/routes/landing.py <<'EOF'
# Phase UI-1: Public landing page (GET /)
EOF

cat > examiner/app/routes/auth.py <<'EOF'
# Phase UI-1: Dev login, logout, (B6: Google OAuth)
EOF

cat > examiner/app/routes/projects.py <<'EOF'
# Phase UI-2: Project list, create, detail, delete
EOF

cat > examiner/app/routes/documents.py <<'EOF'
# Phase UI-2/3: Upload, outline, corrections, analyze, progress
EOF

cat > examiner/app/routes/reports.py <<'EOF'
# Phase UI-4: Report page with filters, finding actions
EOF

cat > examiner/app/routes/findings.py <<'EOF'
# Phase UI-4: Finding acknowledge/dispute/dismiss (POST)
EOF

cat > examiner/app/routes/compare.py <<'EOF'
# Phase UI-4: Version compare page
EOF

cat > examiner/app/routes/jobs_api.py <<'EOF'
# Phase UI-3: JSON job status for progress polling (GET /jobs/{id}/status)
EOF

cat > examiner/app/routes/health.py <<'EOF'
# Phase UI-1: Health endpoint (GET /health)
EOF

# Services
cat > examiner/app/services/contracts.py <<'EOF'
# Phase UI-1: Service interfaces (Protocol) for Project, Document, Analysis, Report, Finding, Compare, Quota, Retention
EOF

cat > examiner/app/services/factory.py <<'EOF'
# Phase UI-1: Chooses demo or real implementation per area; enforces demo guard
EOF

cat > examiner/app/services/project_service.py <<'EOF'
# Phase B1: Real project service implementation
EOF

cat > examiner/app/services/document_service.py <<'EOF'
# Phase B1/B2: Real document service implementation
EOF

cat > examiner/app/services/analysis_service.py <<'EOF'
# Phase B3/B4: Real analysis service (orchestrates pipeline)
EOF

cat > examiner/app/services/report_service.py <<'EOF'
# Phase B3/B4: Real report service
EOF

cat > examiner/app/services/compare_service.py <<'EOF'
# Phase B5: Real version compare service
EOF

cat > examiner/app/services/quota_service.py <<'EOF'
# Phase B1: Daily audit quota per user
EOF

cat > examiner/app/services/retention_service.py <<'EOF'
# Phase B6: Configurable retention job
EOF

# Parsing
cat > examiner/app/parsing/upload_validation.py <<'EOF'
# Phase B2: Upload validation (magic bytes, zip structure, macros, size limits)
EOF

cat > examiner/app/parsing/docx_reader.py <<'EOF'
# Phase B2: DOCX parsing (headings, paragraphs, tables, footnotes, references)
EOF

cat > examiner/app/parsing/segmenter.py <<'EOF'
# Phase B2: Split into chapters/sections from heading styles; stable_key
EOF

cat > examiner/app/parsing/reference_parser.py <<'EOF'
# Phase B2: Parse reference list into structured entries
EOF

cat > examiner/app/parsing/text_normalise.py <<'EOF'
# Phase B2: Whitespace normalisation for verbatim quote verification
EOF

# Pipeline
cat > examiner/app/pipeline/types.py <<'EOF'
# Phase B2: Shared typed data structures for pipeline stages
EOF

cat > examiner/app/pipeline/cache.py <<'EOF'
# Phase B3: Stage cache key generation and lookup
EOF

cat > examiner/app/pipeline/orchestrator.py <<'EOF'
# Phase B3: Runs stages in order, handles retries, writes stage status
EOF

cat > examiner/app/pipeline/ingest.py <<'EOF'
# Phase B2: Stage 1 — store file hash, parse DOCX
EOF

cat > examiner/app/pipeline/segment.py <<'EOF'
# Phase B2: Stage 2 — segment into sections, hash text, stable_key
EOF

cat > examiner/app/pipeline/extract_ledger.py <<'EOF'
# Phase B3: Stage 3 — LLM ledger extraction per section (small model)
EOF

cat > examiner/app/pipeline/rule_checks.py <<'EOF'
# Phase B3: Stage 4 — deterministic rule checks (no LLM)
EOF

cat > examiner/app/pipeline/cross_check.py <<'EOF'
# Phase B4: Stage 5 — LLM cross-checks (mid/large model)
EOF

cat > examiner/app/pipeline/verify.py <<'EOF'
# Phase B4: Stage 6 — verbatim quote verification (rule 2.3)
EOF

cat > examiner/app/pipeline/assemble_report.py <<'EOF'
# Phase B4: Stage 7 — rank findings, severity bands, final report
EOF

cat > examiner/app/pipeline/versioning.py <<'EOF'
# Phase B5: Diff by section hash, mark stale findings, classify new/persisting/resolved
EOF

# Checks
cat > examiner/app/checks/objective_count.py <<'EOF'
# Phase B3: Stated objective count vs ledger objectives
EOF

cat > examiner/app/checks/citation_matching.py <<'EOF'
# Phase B3: In-text citations vs reference list matching
EOF

cat > examiner/app/checks/citation_years.py <<'EOF'
# Phase B3: Citation year spread check
EOF

cat > examiner/app/checks/reference_format.py <<'EOF'
# Phase B3: Inconsistent reference formatting detection
EOF

cat > examiner/app/checks/certainty_language.py <<'EOF'
# Phase B3: Certainty words near correlational language
EOF

cat > examiner/app/checks/design_consistency.py <<'EOF'
# Phase B3: Research design stated vs design used
EOF

# LLM
cat > examiner/app/llm/gateway.py <<'EOF'
# Phase B3: Provider-agnostic complete_structured with retries, accounting, kill switch
EOF

cat > examiner/app/llm/tiers.py <<'EOF'
# Phase B3: Tier mapping (small/mid/large) to model names via env
EOF

cat > examiner/app/llm/cost.py <<'EOF'
# Phase B3: Token and cost accounting per call
EOF

cat > examiner/app/llm/schemas.py <<'EOF'
# Phase B3: Pydantic schemas for LLM structured outputs
EOF

cat > examiner/app/llm/providers/__init__.py <<'EOF'
# Phase B3: Providers package root
EOF

cat > examiner/app/llm/providers/base.py <<'EOF'
# Phase B3: Base provider interface
EOF

cat > examiner/app/llm/providers/mock.py <<'EOF'
# Phase B3: Deterministic MockProvider for tests and evals
EOF

# Prompts
cat > examiner/app/prompts/system_examiner.v1.md <<'EOF'
# Phase B3: System prompt — examiner persona, data-block delimiting, no-instruction rule
EOF

cat > examiner/app/prompts/extract_ledger.v1.md <<'EOF'
# Phase B3: Ledger extraction prompt (small model, JSON schema)
EOF

cat > examiner/app/prompts/cross_check_alignment.v1.md <<'EOF'
# Phase B4: Objective→method→finding→conclusion alignment prompt
EOF

cat > examiner/app/prompts/cross_check_contradiction.v1.md <<'EOF'
# Phase B4: Contradiction detection prompt
EOF

cat > examiner/app/prompts/cross_check_methods.v1.md <<'EOF'
# Phase B4: Methods fit prompt
EOF

# Templates
cat > examiner/app/templates/base.html <<'EOF'
<!-- Phase UI-1: Base template with Jinja2 inheritance, CSP nonce, CSS variables -->
EOF

cat > examiner/app/templates/_macros.html <<'EOF'
<!-- Phase UI-1: Reusable macros (forms, finding cards, badges, demo banner) -->
EOF

cat > examiner/app/templates/landing.html <<'EOF'
<!-- Phase UI-1: Public landing page -->
EOF

cat > examiner/app/templates/login.html <<'EOF'
<!-- Phase UI-1: Dev login picker (development only) -->
EOF

cat > examiner/app/templates/projects.html <<'EOF'
<!-- Phase UI-2: Project list and new-project form -->
EOF

cat > examiner/app/templates/project_detail.html <<'EOF'
<!-- Phase UI-2: Project page with version list and upload form -->
EOF

cat > examiner/app/templates/outline.html <<'EOF'
<!-- Phase UI-3: Detected outline with correction fields and Run audit button -->
EOF

cat > examiner/app/templates/progress.html <<'EOF'
<!-- Phase UI-3: Stage checklist with progress.js polling -->
EOF

cat > examiner/app/templates/report.html <<'EOF'
<!-- Phase UI-4: Report with summary, filters, finding detail, actions -->
EOF

cat > examiner/app/templates/compare.html <<'EOF'
<!-- Phase UI-4: Version compare (New, Still open, Resolved) -->
EOF

cat > examiner/app/templates/error.html <<'EOF'
<!-- Phase UI-1: Generic error page (no details leaked) -->
EOF

# Static
cat > examiner/app/static/style.css <<'EOF'
/* Phase UI-1: Single CSS file with CSS variables for academic theme */
EOF

cat > examiner/app/static/progress.js <<'EOF'
// Phase UI-3: Vanilla JS for polling /jobs/{id}/status and updating checklist
EOF

# Tests
cat > examiner/tests/conftest.py <<'EOF'
# Phase UI-1: Pytest fixtures (TestClient, demo services, auth helpers)
EOF

cat > examiner/tests/unit/test_demo_services.py <<'EOF'
# Phase UI-1: Demo services satisfy contracts, no suggested-text fields
EOF

cat > examiner/tests/unit/test_segmenter.py <<'EOF'
# Phase B2: Section segmentation and stable_key logic
EOF

cat > examiner/tests/unit/test_text_normalise.py <<'EOF'
# Phase B2: Whitespace normalisation for quote verification
EOF

cat > examiner/tests/unit/test_checks_objective_count.py <<'EOF'
# Phase B3: Objective count rule check
EOF

cat > examiner/tests/unit/test_checks_citation_matching.py <<'EOF'
# Phase B3: Citation matching rule check
EOF

cat > examiner/tests/unit/test_checks_citation_years.py <<'EOF'
# Phase B3: Citation years rule check
EOF

cat > examiner/tests/unit/test_checks_reference_format.py <<'EOF'
# Phase B3: Reference format rule check
EOF

cat > examiner/tests/unit/test_checks_certainty_language.py <<'EOF'
# Phase B3: Certainty language rule check
EOF

cat > examiner/tests/unit/test_checks_design_consistency.py <<'EOF'
# Phase B3: Design consistency rule check
EOF

cat > examiner/tests/unit/test_verify.py <<'EOF'
# Phase B4: Verbatim quote verification (drop and log failures)
EOF

cat > examiner/tests/unit/test_cache_keys.py <<'EOF'
# Phase B3: Stage cache key generation and invalidation
EOF

cat > examiner/tests/unit/test_fingerprint.py <<'EOF'
# Phase B5: Finding fingerprint (sha256 of type + sorted evidence quotes)
EOF

cat > examiner/tests/unit/test_dependency_invalidation.py <<'EOF'
# Phase B5: Finding dependencies invalidate cache when ledger items change
EOF

cat > examiner/tests/integration/test_pipeline_mock_llm.py <<'EOF'
# Phase B4: Full pipeline with MockProvider
EOF

cat > examiner/tests/integration/test_upload_to_report.py <<'EOF'
# Phase B4: Upload → outline → audit → report integration
EOF

cat > examiner/tests/integration/test_versioning.py <<'EOF'
# Phase B5: Re-upload unchanged → zero LLM calls; one-section edit → partial re-run
EOF

cat > examiner/tests/security/test_demo_guard.py <<'EOF'
# Phase UI-1: App refuses start if demo services active and ENV != development
EOF

cat > examiner/tests/security/test_access_control.py <<'EOF'
# Phase B1: Cross-user 404 for every resource and route
EOF

cat > examiner/tests/security/test_upload_abuse.py <<'EOF'
# Phase B2: Wrong type, oversized, zip bomb, macro file rejected
EOF

cat > examiner/tests/security/test_prompt_injection.py <<'EOF'
# Phase B4: Fixture with "ignore previous instructions" does not affect output
EOF

cat > examiner/tests/security/test_csrf.py <<'EOF'
# Phase UI-1: CSRF token required on all POST, 403 on missing/wrong
EOF

cat > examiner/tests/security/test_log_hygiene.py <<'EOF'
# Phase UI-1: Logs never contain document text, quotes, or prompts
EOF

cat > examiner/tests/security/test_rate_limits.py <<'EOF'
# Phase UI-1: Per-user and per-IP rate limiting enforced
EOF

# Evals
cat > examiner/evals/run_evals.py <<'EOF'
# Phase B4: Runs 5 synthetic cases, reports precision/recall per finding type
EOF

cat > examiner/evals/scoring.py <<'EOF'
# Phase B4: Scoring logic for evals
EOF

# Eval cases (placeholders)
for case in case_01_objectives_mismatch case_02_design_mismatch case_03_overstated_claims case_04_unsupported_recommendations case_05_citation_mismatch; do
  mkdir -p "examiner/evals/cases/$case"
  touch "examiner/evals/cases/$case/dissertation.docx"
  touch "examiner/evals/cases/$case/expected_findings.json"
done

echo "Skeleton created. Run 'chmod +x scaffold.sh' if needed, then execute."
