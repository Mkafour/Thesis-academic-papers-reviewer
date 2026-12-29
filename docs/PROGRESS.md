EXAMINER MVP — PROGRESS
Last updated: 2026-12-29

================================================================
PHASE STATUS — roughly 90% complete
================================================================
B1 (project/document CRUD)         DONE — real, DB-backed
B2 (upload, parsing, DOCX-only)    DONE — real, DB-backed
B3 (pipeline: ledger/rules/LLM)    DONE — real, DB-backed
B4 (report, findings, actions)     DONE — real, DB-backed
UI-4 (version compare)             DONE — real, DB-backed (this session: RealCompareService)
Viva Prep (new feature)            DONE — real, DB-backed, generated automatically per audit
Observability / admin page         NOT STARTED — next up
B6 (Google OAuth, sessions, admin) NOT STARTED — deliberately last

================================================================
ARCHITECTURE (standing facts — do not re-litigate)
================================================================
- FastAPI + Jinja2, SQLAlchemy 2.x. SQLite only.
- Alembic IS actually used and kept in sync (CORRECTION from an earlier version of this file,
  which wrongly said Alembic was pinned but unused — confirmed this session: migrations/versions/
  has real revisions, `alembic current`/`alembic heads` both matched head, schema matched models.py
  exactly before this session's change, and the new viva_questions migration applied cleanly).
  Always generate a migration (`alembic revision --autogenerate -m "..."`) after any model change,
  then `alembic upgrade head`. The `ruff format` post-write hook fails (ruff not installed as an
  entrypoint) — harmless, the migration file itself is still written correctly; ignore that error.
- DOCX-only, no PDF, ever, and no PDF→DOCX converter. Reasoning: PDF is a larger, more historically
  vulnerable attack surface than DOCX's defusedxml-hardened zip+XML parsing, and — more decisively —
  PDF has no native heading/style structure, so even a safe conversion wouldn't produce usable
  section structure.
- LLM runs entirely locally via Ollama (model qwen3.5:9b, CPU-only, no GPU — non-negotiable). A full
  ledger-extraction pass on ~100 pages takes ~20–25 minutes with normal per-chunk timing variance.
- No AI argumentation/opinion, ever. The AI never constructs persuasive or comparative arguments not
  grounded in the student's own document. Every finding and every viva question is anchored to a
  verbatim quote. This is now embodied in three places: the rules-based checks (quotes only), the
  alignment cross-check (model returns a categorical verdict, never prose), and Viva Prep (model only
  ever turns one of the student's own sentences into a question — explicitly forbidden from
  evaluating, suggesting improvements, or comparing to alternatives; output validated, with a fixed
  template fallback if it isn't).
- Image/chart content analysis is ruled out (no vision-capable local model, would likely double
  CPU-only runtime, no verbatim-quote-equivalent verification mechanism for image content).
- Caption/table structural checks were fully designed but the user explicitly dropped them to focus
  energy elsewhere — no code was written for this, not planned.
- .gitignore was MISSING entirely until this session (a standing decision to never commit .env,
  *.db/*.sqlite, or storage/ existed only on paper). Fixed this session — now covers __pycache__,
  .venv, .env, *.db*, storage/, patch_*.py, .pytest_cache, *.egg-info. No secrets or db files were
  ever actually committed (checked via `git ls-files`), so no history cleanup was needed.
- Working method: one phase/step at a time, each gated by passing tests. Patches delivered as atomic,
  idempotent Python scripts with assert anchors, pasted directly into the terminal via heredoc — never
  as a downloadable file. One-off patch_*.py scripts are deleted immediately after their tests pass;
  don't let them accumulate in the repo root (several had piled up from past sessions — cleaned out
  this session, now also gitignored so it can't recur).

================================================================
THIS SESSION'S WORK
================================================================
1. Fixed two real code-review-caught issues in the argument cross-check (_check_alignment in
   app/pipeline/audit_checks.py):
   - "not_addressed" findings now say how many deliveries were checked, with a visible
     "(showing 3 below)" note when the evidence list is truncated, instead of silently capping at 3.
   - The "cannot_tell" roll-up finding now carries real evidence (the actual ambiguous objectives'
     own verbatim quotes) instead of an empty evidence list.
   - Two other review points (unused `matched_items` on "addressed" verdicts; "Defense Probes" for
     weak causal leaps/narrow scope) were deliberately deferred, not bugs — see Viva Prep below,
     which resolves both "in a different angle."

2. Implemented RealCompareService (app/services/compare_service.py) for cross-version finding
   history. Discovered mid-session that CompareView/CompareService/the /projects/{id}/compare route
   and compare.html template already existed in full (schema, route, template) — only the real
   service was missing, wired to DemoCompareService instead. Wrote RealCompareService matching the
   existing fingerprint-diff contract exactly (same new/persisting/resolved logic as the demo
   service, against real Document/Finding rows, scoped by owner_id). Wired into
   app/services/wiring.py. 4 new tests in tests/unit/test_real_compare_service.py.

3. Built Viva Prep — grounded practice/defense questions, the "trivia questions" feature, generated
   automatically as part of every audit run:
   - New pipeline stage `generate_viva` (app/pipeline/viva.py), runs right after `cross_check`.
   - Three sources, in order of how much new model work they need:
     (a) Every open finding's existing examiner_question — free, read directly from Finding at
         render time, not duplicated into storage.
     (b) Every objective the cross-check stage found "addressed" — re-reads the cache
         _check_alignment already wrote (no new LLM call), turns it into a templated question
         stitching the objective and its matched finding/claim together verbatim. This is what
         finally uses `matched_items`, which was previously computed and discarded.
     (c) Every other ledger item not covered by (a)/(b) — one new, narrowly-scoped LLM call per
         item, phrased by the project's level (app.pipeline.rules.level_key — BSc/Diploma get
         plain "explain in your own words," PhD gets "explain the theoretical/methodological basis
         and implications"), capped at clamp(round(leftover_count × 0.25), 8, 30), filtered for
         substance (≥8 words). Output validated (must end in "?", length-bounded, rejects
         comparison phrasing) with a fixed fallback template if invalid.
   - New table `viva_questions` (migration 11ed9935c624), new `VivaQuestionView`/`VivaView` schemas,
     `VivaService` contract, `RealVivaService` (merges findings + stored VivaQuestion rows, ranked by
     priority: objectives/hypotheses first, methodology next, everything else last), new route
     `/documents/{id}/viva`, new template viva.html, linked from the bottom of report.html.
   - 7 new tests (4 stage-level in test_pipeline_viva_stage.py, 3 service-level in
     test_real_viva_service.py).
   - This explicitly resolves the two deferred code-review points from item 1 above, and is built to
     never cross the "no AI argumentation" line — see ARCHITECTURE section.

4. Repo hygiene: created the missing .gitignore, deleted 6 accumulated one-off patch_*.py scripts
   from repo root (their changes were already applied and tested), confirmed migrations/examiner.db
   are actually in sync (see ARCHITECTURE correction above).

Full test suite: 351 passing (up from 340 at the start of this session).

================================================================
OPEN DECISIONS (for B6, discussed ahead of schedule — not yet built)
================================================================
- Auth: Google OAuth as the only sign-in for ordinary users (no local passwords to store/reset).
  Admin-provisioned accounts use a signed, single-use, time-limited invite link (not a
  system-generated password + forced reset — a temporary password has to travel somewhere, usually
  email, which isn't guaranteed private).
- Admin page access control: logged-in, provider-verified email checked against a server-side
  ADMIN_EMAILS setting on every request. Nothing in any request body/form/query ever carries an
  is-admin field, so there is nothing for a tampered request (e.g. via Burp Suite) to flip.
  Admin creates new users directly from the admin page (user's own idea, validated as sound) rather
  than self-serve signup.
- Still unresolved: does a Google Cloud OAuth client (ID + secret) already exist? Must be confirmed
  before B6 code is written. Self-serve email+password signup was also floated as a third option but
  advised against for now (adds hashing, reset-flow, brute-force-protection surface) — not fully
  locked, can revisit when B6 starts.

================================================================
NEXT IMMEDIATE STEPS (AGREED ORDER)
================================================================
1. This progress.txt update — DONE.
2. Observability/admin page (job failure rates, LLM call latency/token stats) — NOT STARTED, gated
   by the ADMIN_EMAILS design above.
3. B6 — Google OAuth, session timeouts, admin invite-by-email — NOT STARTED, last by explicit
   request.

================================================================
BACKLOG / PARKED (not current work, keep as reminders)
================================================================
- Global thesis-examination research review: user shared detailed research on how theses are
  examined across five regional models (UK/Commonwealth external-examiner, North American
  committee/defense, Continental European/Nordic public opposition, East Asian structured rubric,
  thesis-by-publication), nine audit layers (A–G), a Diploma→BSc→MSc→PhD expectations matrix, 100-point
  scoring rubrics, viva voce question types, post-defense correction matrices, and regulatory sources
  (Dublin Descriptors, UK QAA, US CGS, Australian AQF, Kenya CUE/IUCEA). Reviewed and discussed in
  detail; explicitly parked by the user ("keep it as reminder") rather than built. What's already
  architecturally aligned: the project.level/policy_for(level) connection, the "golden thread"
  pattern (now embodied by the argument cross-check + Viva Prep), structural/presence-based checks.
  What's in direct tension with "no AI opinion": synthesis-quality judgment, design-rigor assessment,
  discussion-depth assessment. Fully out of scope: plagiarism detection, numeric grading.
- `_macros.html` template tweak to visually label evidence entries by their "role" key (objective /
  finding_checked / ambiguous_objective / matched_finding / source_statement) — cosmetic, low
  priority, not yet implemented.
- ARCHITECTURE.md, SECURITY.md, ASSUMPTIONS.md rewrites — deferred until after the three current
  steps are done ("we will write them after building").
- Nemotron (via OpenRouter) as an A/B comparison for viva-question phrasing quality against the
  local qwen3.5:9b — user's own idea, for their own testing, not a planned production change (local
  Ollama stays the production path regardless of what the comparison shows).
- test_db.py at repo root is a legitimate dev utility (quick DB setup verification), not clutter —
  could move into a scripts/ folder eventually, not urgent.

================================================================
KEY DECISIONS LOG (standing, do not re-litigate without good reason)
================================================================
- No PDF support, ever, and no PDF→DOCX converter.
- No AI argumentation/opinion — see ARCHITECTURE section for how this is enforced everywhere,
  including in Viva Prep.
- Never commit .env, *.db/*.sqlite, or anything under storage/ to git — now actually enforced via
  .gitignore (was previously only a stated intention).
- B6 (auth) is deliberately saved for last, after docs/observability/admin-page steps.
- Alembic is real and must be kept in sync — generate + apply a migration after every model change.
- Patch scripts are scratch, not permanent: delete them once their tests pass.