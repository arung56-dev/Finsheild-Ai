# FinShield AI — Intelligent Financial Fraud Detection & Investigation Platform

**Cross-Channel Financial Fraud Intelligence** unifying UPI Transaction Anomaly Detection, Money Mule Network Graph Analysis, and Account Takeover Detection into a single explainable investigation workspace backed by **PostgreSQL 16** (`postgres:16-alpine` in Docker; compatible with PostgreSQL 16–18), **SQLAlchemy**, and **Alembic** migrations.

> **Important Scope Notice:** FinShield AI uses simulated financial accounts, transactions, and login telemetry for demonstration and evaluation. It does not connect to live bank accounts, payment rails, or real customer credentials, and algorithmic detections are surfaced as investigative leads requiring human review rather than confirmed criminal determinations.

---

## Key Features

### 1. AI-Powered UPI Fraud Detection (Module 1)
- Monitors incoming/outgoing simulated UPI transactions (`P2P`, `P2M`, `TRANSFER`) with search, risk-tier filtering, sorting, and pagination.
- Combines **statistical baseline analysis** (per-account amount z-score, amount ratio, 24h behavioral spend shift), **rule-based indicators** (1h/24h velocity bursts, unseen beneficiaries, unusual hours, prior recipient flags), and an **unsupervised Isolation Forest** (`scikit-learn`) trained on baseline normal transactions.
- Separates **Risk Score (0–100)** (`Low`, `Medium`, `High`, `Critical`) from **Confidence**, clearly distinguishing observed facts, algorithmic anomalies, inferences, and uncertainty notes.
- Supports live simulated & cross-bank transaction ingestion (`POST /api/upi/transactions`) with duplicate validation and automatic `external_stub` account creation for unknown external counterparties.

### 2. AI-Based Money Mule Network Detection (Module 2)
- Constructs a directed **NetworkX** graph from persisted `accounts` and `transactions` records.
- Computes **degree centrality**, **betweenness centrality**, **PageRank**, **directed cycle participation**, **multi-source fan-in / fan-out**, **dormant account reactivation**, and **rapid pass-through forwarding** (`<= 90 min` with magnitude retention check).
- Applies a merchant false-positive guardrail so normal P2M merchant hubs without outward forwarding are not flagged solely on connectivity.
- Uses community detection (`greedy_modularity_communities`) to isolate suspicious clusters and provides an interactive **D3.js** network graph with zoom, pan, node selection, cluster highlighting, and upstream/downstream money-flow path tracing.

### 3. Intelligent Account Takeover Detection (Module 3)
- Monitors simulated login telemetry (device fingerprint, browser, simulated IP/network identifier, approximate location, auth method, status).
- Detects unseen devices, consecutive failed login bursts, multi-device switches, unusual login hours, **Haversine improbable travel velocity**, and **post-login high-risk transactions**.
- Displays trusted vs. newly detected devices, chronological security timelines, and step-up verification recommendations.

### 4. Unified Cross-Module Fraud Intelligence Engine
- Correlates signals across all three modules using verified **temporal proximity** and **directed fund-flow paths** rather than naively averaging scores.
- Scores unified incidents using signal severity, evidence reliability, cross-module synergy (`CORR-01` ATO→UPI, `CORR-02` UPI→Mule, `CORR-03` Tri-Module Convergence), and single-signal / false-positive guardrails.
- Prevents over-correlation by keeping unrelated suspicious accounts separated into distinct investigations.

### 5. Investigation Management Center, PDF Dossiers & Analytics
- Full case workflow (`New`, `Under Review`, `Escalated`, `Resolved`, `False Positive`) persisted in PostgreSQL with decision summaries, investigator notes, and security audit logs.
- One-click **ReportLab PDF Investigation Dossiers** and **CSV exports** (`transactions`, `alerts`, `investigations`).
- Synthetic benchmark evaluation (2,500 overlapping & noisy records across `Train` / `Validation` / `Test` splits without label leakage) reporting Precision, Recall, F1-score with bootstrap 95% confidence intervals, PR-AUC, FPR, FNR, and confusion matrix — labeled as **synthetic benchmark, not production accuracy**.

---

## Technology Stack

- **Frontend:** React 18, TypeScript 5.6, Vite 5.4, Tailwind CSS, React Router, `@tanstack/react-query`, Recharts, D3.js, Lucide React, Node.js 22 (CI/Docker), Vitest + React Testing Library, Playwright E2E
- **Backend:** Python 3.12 (target runtime in Docker/CI/Ruff/Black), FastAPI, Pydantic, SQLAlchemy 2.x, Alembic, `psycopg2-binary`, NetworkX, `scikit-learn`, NumPy, `joblib`, ReportLab, PyJWT, Pytest + HTTPX
- **Database:** **PostgreSQL 16** (`postgres:16-alpine` in Docker Compose; `finshield_ai` database managed via Alembic migrations; SQLite supported for isolated test execution)

---

## Database Schema Overview

- **Database Name:** `finshield_ai` (PostgreSQL)
- **Migration Revision:** `f898fbbdc2d2` (`add_tx_covering_indexes`, chained from `b41efd833312` -> `9debd1f14159` -> `e399e1fa545d` -> `f898fbbdc2d2`)
- **Core Tables (14 application tables + `alembic_version`):**
  1. `roles` — RBAC role definitions (`admin`, `analyst`, `investigator`) and permission lists
  2. `users` — Authenticated operators linked via `role_id -> roles.id` with salted `scrypt` password hashes
  3. `token_blacklist` — Revoked JWT `jti` claims persisted on logout
  4. `accounts` — Financial account baselines, UPI IDs, cross-bank `bank_code`/`ifsc_prefix`/`visibility` (`full`, `partial`, `external_stub`), `data_source`, home coordinates, risk scores (`0–100` check constraint)
  5. `devices` — Known/trusted device fingerprints with `UNIQUE(account_id, device_fingerprint)`
  6. `login_events` — Simulated login telemetry, risk scores, explanations, indexed by `(account_id, timestamp)`
  7. `transactions` — Financial transfers with `amount > 0`, `sender_account_id <> receiver_account_id`, covering analytics indexes, and `data_source`
  8. `account_relationships` — Aggregated directed account-to-account edge metrics with `UNIQUE(source_account_id, target_account_id)`
  9. `mule_clusters` — Detected suspicious graph clusters and centrality summaries
  10. `fraud_alerts` — Module-level and cross-module alerts linked to accounts, transactions, logins, clusters, assignee, and `sla_due_at`
  11. `investigations` — Unified incident dossiers with persisted status, decision summary, timelines, and risk/correlation scores
  12. `investigation_evidence` — Correlated evidence items with signal weight and reliability scores
  13. `investigator_notes` — Timestamped investigator notes linked to `investigations` and `users`
  14. `audit_logs` — Security and investigation action audit trail

---

## Database Setup, Migrations & Seeding Guide

### 1. Create the PostgreSQL Database
Ensure PostgreSQL 16+ is running, then create the `finshield_ai` database:
```powershell
psql -h 127.0.0.1 -U postgres -d postgres -c "CREATE DATABASE finshield_ai;"
```

### 2. Configure Environment Variables (`backend/.env`)
Copy `backend/.env.example` to `backend/.env` and set your PostgreSQL credentials (never commit `.env` or hardcode passwords in source code; URL-encode special characters such as `@` as `%40`). By default `ENVIRONMENT=production` (no demo users seeded and `/api/auth/demo-login` disabled); for local development opt in with `ENVIRONMENT=development` and `ENABLE_DEMO_LOGIN=true`:
```env
APP_NAME="FinShield AI"
ENVIRONMENT=development
ENABLE_DEMO_LOGIN=true
DATABASE_URL=postgresql+psycopg2://postgres:YOUR_PASSWORD@127.0.0.1:5432/finshield_ai
FINSHIELD_SECRET_KEY=replace-with-a-strong-random-secret-key-min-32-chars
RATE_LIMIT_BACKEND=memory
ACCESS_TOKEN_EXPIRE_MINUTES=480
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:4173
```

### 3. Run Alembic Migrations
```powershell
cd "C:\Finsheild Ai\backend"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```
To generate future migrations after model edits:
```powershell
.\.venv\Scripts\alembic.exe revision --autogenerate -m "describe_change"
.\.venv\Scripts\alembic.exe upgrade head
```

### 4. Seed Synthetic Demonstration Data
```powershell
cd "C:\Finsheild Ai\backend"
.\.venv\Scripts\python.exe -m app.seed_db
# To reset and re-seed from scratch:
.\.venv\Scripts\python.exe -m app.seed_db --force-reset
```

---

## Run locally

### Option A: Docker Compose (PostgreSQL + Backend + Frontend)
```powershell
$env:POSTGRES_PASSWORD = "choose-a-strong-db-password"
$env:FINSHIELD_SECRET_KEY = "choose-a-random-secret-key-with-32-plus-characters"
$env:ENVIRONMENT = "development"
$env:ENABLE_DEMO_LOGIN = "true"
$env:VITE_DEMO_MODE = "true"
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000`

### Option B: Manual Local Setup (Windows / Linux)

### 1. Backend Setup & Run
```powershell
cd "C:\Finsheild Ai\backend"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.seed_db
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- Health check (verifies PostgreSQL connectivity): `http://127.0.0.1:8000/api/health`
- FastAPI Swagger API docs: `http://127.0.0.1:8000/docs`

### 2. Frontend Setup & Run (in a second terminal)
```powershell
cd "C:\Finsheild Ai\frontend"
npm install
npm run dev
```
- Web application URL: `http://localhost:5173` *(if ports `5173`/`8000` are occupied by another app, pass `--port 8001` for backend and `VITE_PORT=5174 VITE_PROXY_TARGET=http://127.0.0.1:8001` for Vite).*

---

## Demo Credentials

| Role | Username | Password | Capabilities |
| :--- | :--- | :--- | :--- |
| Administrator | `admin` | `Admin@FinShield2026` | Full platform access, demo controls, audit logs |
| Fraud Analyst | `analyst` | `Analyst@FinShield2026` | Detection analysis, case review, notes, reports |
| Lead Investigator | `investigator` | `Investigator@FinShield2026` | Investigation workflow, escalations, PDF dossiers, audit logs |

*(Demo accounts are seeded and one-click role sign-in buttons are enabled **only** when running with `ENVIRONMENT=development`, `ENABLE_DEMO_LOGIN=true`, and `VITE_DEMO_MODE=true`. In default `production` mode, no default passwords are created; provision users via `python -m app.create_user`.)*

---

## Hackathon Demo Scenarios

Use the **Demo Mode Control Bar** in the top header of the console:
1. **Scenario A (`scenario_a`) — Suspicious UPI Activity:** Injects rapid late-night high-value transfers from low-volume account `ACC-1042` to unseen recipients.
2. **Scenario B (`scenario_b`) — Money Mule Network:** Injects multi-source aggregation (`ACC-1071..1073 -> ACC-1081`) rapidly forwarded through layered accounts (`ACC-1082..1085`) with a circular loop.
3. **Scenario C (`scenario_c`) — Connected ATO + UPI + Money Mule (Flagship):** Demonstrates unrecognized-device & anomalous-location login on `ACC-1024`, followed within minutes by high-value UPI transfers into a connected mule cluster (`ACC-1091..1095`), unified into a single cross-module investigation.
4. **Reset Demo:** Restores the PostgreSQL database cleanly to the deterministic baseline dataset.

---

## Automated Tests

```powershell
# Backend integration, security, cross-bank, scalability, evaluation & migration tests (33 tests)
cd "C:\Finsheild Ai\backend"
.\.venv\Scripts\python.exe -m pytest -v

# Frontend lint, TypeScript build, Vitest unit suite (7 tests) & Playwright E2E smoke test (1 test)
cd "C:\Finsheild Ai\frontend"
npm run lint
npm run build
npm test
npm run test:e2e
```

---

## Known Limitations
- All accounts, transactions, device fingerprints, and IP/location telemetry are **simulated** (or CSV-imported test data); IP coordinates are approximate demonstration values and do not establish real physical location.
- Detection accuracy metrics reported in Analytics are measured on **synthetic benchmark data** (`2,500` overlapping/noisy records) and **do not establish production banking accuracy**.
- Automated `pytest` suites run against isolated temporary SQLite databases so they never mutate live PostgreSQL `finshield_ai` data; live PostgreSQL persistence and schema constraints are verified directly against PostgreSQL.
