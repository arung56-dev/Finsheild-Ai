# FinShield AI — Upgrade Changelog (Phases 0–5)

## Acceptance Criteria Verification

- [x] **App refuses to start in production with a missing/weak secret key.** (`Settings._validate_secret_key` in `backend/app/config.py`; verified by `test_production_rejects_weak_or_missing_secret`.)
- [x] **No credentials appear in the frontend bundle or login form defaults.** (`LoginPage.tsx` defaults empty, dev-only quick login calls backend `POST /api/auth/demo-login` only when `VITE_DEMO_MODE=true`; verified by Vitest and `vite build`.)
- [x] **Analyst role gets 403 on reset/run-all/scenario; reset requires confirmation.** (DB-backed `roles.permissions_json` + `require_permission("demo_control")` + `DemoResetRequest(confirm="RESET")`; verified by `test_rbac_permissions_and_demo_reset_confirmation` and `test_alert_queue_account_360_and_role_permissions`.)
- [x] **A transaction to an unknown receiver is ingested (stub created) and scored with a lower-confidence note, instead of returning 404.** (`resolve_or_create_account_stub` in `backend/app/services/account_stub.py`, split `sender_signals`/`counterparty_signals`; verified by `test_unknown_receiver_creates_external_stub_and_splits_signals`.)
- [x] **CSV import with 10,000 rows completes, shows per-row errors, and supports dry run.** (`backend/app/services/import_service.py` + `POST /api/import/{accounts|transactions}`; verified by `test_10000_row_csv_import_validation_and_dry_run` and Vitest `ImportDataPage` test.)
- [x] **50 parallel ingests produce 50 unique transaction ids.** (`ULID` transaction IDs + savepoint/lock concurrency safety in `analyze_neighborhood`; verified by `test_parallel_50_ingests_produce_unique_ids`.)
- [x] **Transaction list endpoint uses SQL pagination; 200k-row benchmark meets the targets above.** (SQL `WHERE`/`ORDER BY`/`LIMIT`/`OFFSET`, covering indexes `idx_tx_analytics_cover` & `idx_tx_time_cover`, and watermark-validated `stats_cache`; measured **max 22.1 ms** on `/api/upi/transactions?page=..&page_size=25` [target `< 300 ms`] and **max 15.1 ms** on `/api/dashboard/overview` [target `< 1,000 ms`] across 200,000 rows.)
- [x] **Ingesting one transaction no longer retrains the model.** (`analyze_single_transaction` loads persisted `models_store/upi_iforest.joblib`; verified by `test_single_ingest_does_not_retrain_model`.)
- [x] **401 mid-session returns the user to the login page.** (`notifyUnauthorized` clears memory/`sessionStorage` token and dispatches `finshield:unauthorized`; verified by Vitest 401 redirect test.)
- [x] **`docs/CONSTRAINTS.md` matches the actual code values.** (Synchronized 1:1 with `backend/app/detection_config.py`, `rate_limit.py`, `import_service.py`, `alerts.py`, and `schemas/common.py`.)
- [x] **`pytest`, `npm run build`, `npm test`, `lint` all pass in CI.** (33/33 backend pytest tests, `ruff check`, `black --check`, `eslint`, `prettier --check`, `tsc -b && vite build`, 7/7 Vitest tests, and 1/1 Playwright E2E smoke test pass; `.github/workflows/ci.yml` targets Python 3.12 and Node 22.)

---

## Hardening & Review Follow-Up (Phases 1–4)

### Phase 1 — Secure by Default
- Changed default `ENVIRONMENT` to `"production"` in `backend/app/config.py`, `backend/.env.example`, `docker-compose.yml`, and `README.md`; development mode requires explicit `ENVIRONMENT=development`.
- Gated `/api/auth/demo-login`, startup auto-seeding in `main.py`, and demo credential creation in `seed_default_users` strictly behind `ENVIRONMENT=development` **AND** `ENABLE_DEMO_LOGIN=true`.
- Added security response headers (`Content-Security-Policy`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`) in `frontend/nginx.conf`, non-root `appuser` + `/api/health` `HEALTHCHECK` in `backend/Dockerfile`, and `build_login_rate_limiter()` (`RATE_LIMIT_BACKEND`, `REDIS_URL`) in `backend/app/utils/rate_limit.py`.

### Phase 2 — Honest Evaluation Metrics
- Rewrote `build_labeled_evaluation_dataset()` (`backend/app/services/synthetic_data.py`) to **2,500** overlapping/noisy records (normal `amount_ratio` up to ~4.2, stealth fraud starting ~1.4–1.6, 2.5% label noise, 173 fraud cases in the 500-row held-out test split).
- Added **PR-AUC** (`average_precision_score`) and deterministic **95% bootstrap confidence intervals** (`200` resamples) in `backend/app/ml/upi_model.py`.
- Removed `ground_truth_label` from production `IsolationForest` training in `transaction_detection.py` and `/api/upi/retrain` (`rule_filtered` / `unsupervised`), keeping `ground_truth_label` strictly inside the evaluation harness.
- Updated `AnalyticsPage.tsx` and `README.md` to label metrics explicitly as **"synthetic benchmark, not production accuracy"**.

### Phase 3 — Code Quality & Hardening
- Removed duplicate `GET /api/accounts` from `backend/app/api/demo.py` (retaining paginated `api/accounts.py`).
- Added `sanitize_csv_cell` (`backend/app/utils/csv_safety.py`) neutralizing `=`, `+`, `-`, `@` formula prefixes across `api/investigations.py` and `api/dashboard.py`.
- Replaced broad `except Exception` handlers with specific exception classes and warning logs across `upi_model.py`, `import_routes.py`, `import_service.py`, `account_takeover_detection.py`, `transaction_detection.py`, `mule_network_detection.py`, `security.py`, and `database.py`.
- Added `artifact_sha256` verification in `UPIAnomalyModel.save()` / `load()` before calling `joblib.load()`.
- Added `:focus-visible` outlines, `aria-label` landmarks/tables/buttons, `role="dialog"` + `Escape` modal dismissal, and keyboard selection (`tabindex`, `Enter`/`Space`) in `MuleNetworkGraph.tsx`, plus a Playwright E2E smoke test (`frontend/e2e/smoke.spec.ts`).

### Phase 4 — Docs & Repo Hygiene
- Synchronized `README.md`, `CHANGELOG.md`, `VERIFICATION_REPORT.md`, `docker-compose.yml`, and `.github/workflows/ci.yml` on Python `3.12` target, PostgreSQL `16` (`postgres:16-alpine`), Alembic head `f898fbbdc2d2`, and actual test counts (**33** backend pytest, **7** Vitest, **1** Playwright E2E).
- Regenerated `VERIFICATION_REPORT.md` from observed outputs and added `scripts/clean_zip.md`.

---

## Phase-by-Phase Summary

### Phase 0 — Repo Hygiene & Tooling
- Added root `.gitignore` excluding `.venv/`, `__pycache__/`, `*.db`, `.env`, `models_store/*.joblib`, `node_modules/`, `dist/`, and `.coverage`.
- Generated pinned `backend/requirements.lock`; configured `backend/pyproject.toml` for `ruff` and `black` (`line-length = 110`).
- Added `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `docker-compose.yml` (Postgres + backend + frontend), `README.md` Docker/local instructions, and `.github/workflows/ci.yml`.
- Configured ESLint 9 (`frontend/eslint.config.js`), Prettier (`frontend/.prettierrc`), and installed `@tanstack/react-query` + `vitest`.

### Phase 1 — Security Fixes
- Removed hardcoded fallback `secret_key` in `backend/app/config.py`; enforced `FINSHIELD_SECRET_KEY` (>= 32 chars, non-legacy) in non-development environments, plus ephemeral dev secret fallback and `SEED_DEMO_USERS`.
- Added sliding-window `InMemoryLoginRateLimiter` behind `RateLimiter` ABC (`5` failed attempts / `900s` -> `429`), JWT `jti` claim + `token_blacklist` table (`9debd1f14159`), and `POST /api/auth/logout`.
- Enforced DB-backed `roles.permissions_json` (`require_permission(...)`) across all routes, restricted `/api/demo/*` to `admin` `demo_control` (disabled in production), required `{"confirm": "RESET"}` on reset, restricted CORS methods/headers, and added admin `GET/POST /api/users` + `backend/app/create_user.py`.
- Cleared prefilled credentials from `LoginPage.tsx`, gated demo quick-login behind `VITE_DEMO_MODE=true` + dev-only backend `/api/auth/demo-login`, switched token storage to memory + `sessionStorage`, and added global 401 redirect.

### Phase 2 — Cross-Bank Support & Bulk CSV Import
- Migrated `accounts`, `transactions`, and `fraud_alerts` (`e399e1fa545d`) with `bank_code`, `ifsc_prefix`, `visibility` (`full` | `partial` | `external_stub`), `data_source`, `assigned_to_id`, and `sla_due_at`.
- Added `backend/app/services/account_stub.py` to parse bank suffixes/IFSC codes and auto-create `external_stub` accounts instead of rejecting unknown counterparties with 404.
- Split UPI transaction scoring into `sender_signals` and `counterparty_signals`, skipping missing-history penalties for stubs while lowering confidence and emitting uncertainty notes.
- Updated Money Mule graph scoring to assign `0.0` centrality risk to `external_stub` nodes and compute cluster `coverage`.
- Added `POST /api/import/accounts` and `POST /api/import/transactions` streaming up to 10 MB / 100,000 rows with `column_mapping`, `dry_run`, and per-row error reporting, paired with `ImportDataPage.tsx`, Dashboard `data_coverage`, and dashed stub styling in `MuleNetworkGraph.tsx`.

### Phase 3 — Scalability, ML Lifecycle & Detection Config
- Created `backend/app/detection_config.py` (`FINSHIELD_CFG_*` env-overridable) and wired every UPI, Mule, ATO, Correlation, and Risk Tier threshold to `get_detection_config()`.
- Added `joblib` model persistence (`models_store/upi_iforest.joblib`), vectorized `score_batch()` on `UPIAnomalyModel` (eliminating per-row IsolationForest overhead), `/api/upi/model-info`, `/api/upi/retrain`, and `/api/settings/constraints`.
- Bounded `_find_short_cycles` (`cycle_max_count=500`, `cycle_time_budget_seconds=2.0`, `truncated` flag), hardened `analyze_neighborhood` against concurrent inserts using nested savepoints + lock, tightened cycle cluster admission so normal P2P loops do not merge unrelated accounts, and replaced hardcoded 2026 dates in `synthetic_data.py` with relative UTC timestamps while keeping `expand_baseline_dataset` compatible.
- Rewrote transaction, ATO, and dashboard overview endpoints to SQL pagination/aggregates, added covering indexes (`f898fbbdc2d2`), and added watermark-validated `stats_cache.py`.
- Added `verify` / Alembic head startup guard in `backend/app/database.py` for non-development deployments (`render_as_batch=True` in `alembic/env.py` for cross-dialect SQLite/Postgres migration tests).

### Phase 4 — Frontend Upgrade & Triage Workflows
- Added `backend/app/api/alerts.py` (`GET /api/alerts`, `GET /api/alerts/assignees`, `PATCH /api/alerts/{id}/assign`, `POST /api/alerts/bulk-status`), `backend/app/api/accounts.py` (`GET /api/accounts`, `GET /api/accounts/{id}/360`), and `GET /api/investigations/export`.
- Added `AlertQueuePage.tsx`, `Account360Page.tsx`, `ErrorBoundary.tsx`, `ToastContext.tsx`, `ThemeContext.tsx` (dark navy default + light toggle), `Skeleton.tsx`, and `@tanstack/react-query` hooks (`useQueries.ts`).
- Upgraded `SettingsPage.tsx` (constraints + model lifecycle + Alembic status + admin retrain), `AnalyticsPage.tsx` (`held_out_evaluation` DB comparison), `UpiFraudPage.tsx` (`sender_signals` vs `counterparty_signals` + filtered CSV export), `InvestigationsPage.tsx` (filtered CSV export), and `LandingPage.tsx` (3 steps, 3 modules, honest telemetry disclosure).
- Added route-level `React.lazy` code splitting in `App.tsx`, reducing initial JS entry chunk to **239.86 kB (74.43 kB gzipped)**.

### Phase 5 — Tests, Quality Gates & Documentation
- Added `tests/test_phase4_5_coverage.py` (detector unit tests, role permission matrix, Account 360, 10,000-row CSV dry-run/commit, empty-DB-to-head Alembic migration) alongside `test_finshield.py`, `test_phase1_security.py`, `test_phase2_crossbank.py`, and `test_phase3_scalability.py`.
- Added Vitest component tests for `ImportDataPage` dry-run/error preview and `AlertQueuePage` SLA/assign/bulk-status actions in `frontend/src/test/app.test.tsx` (7/7 passing).
- Added `docs/CONSTRAINTS.md` documenting all live detection, rate-limit, import, RBAC, and SLA rules.
