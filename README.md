# DataGuard

**Live demo:** https://dataguard.scythe3d.hackclub.app
**Repository:** https://github.com/Scythe3D/Scythe3D-DataGuard

## 1. Overview

DataGuard is a data quality workbench for tabular datasets. Upload a CSV or Excel file, profile it automatically, define validation rules per column, run statistical anomaly detection, inspect every finding, and export the results.

## 2. Problem and purpose

Messy spreadsheets are where data bugs hide — wrong types, missing values, duplicates, and outliers that silently corrupt downstream analysis. DataGuard gives a local, inspectable workflow for finding those problems *before* they reach a report or model, with every finding traceable to a specific row and column.

## 3. Main features

- CSV and XLSX import with automatic profiling: per-column statistics, inferred types, missingness, distinct counts, and duplicate detection
- Validation rule engine: required, unique, type, numeric range, string length, allowed values, regex pattern, date range, email format, and whitespace rules
- Anomaly detection with multiple methods (IQR, z-score, modified z-score, rare-category frequency, date bounds/distance) and configurable thresholds
- Finding inspection with row/column context, filtering, and CSV export
- Complete HTML reports and print-to-PDF workflows
- Multi-user accounts with strict per-user data isolation

## 4. Technology stack

- **Frontend:** React, TypeScript, Vite
- **Backend:** FastAPI, SQLAlchemy, SQLite, pandas, openpyxl
- **Auth:** cookie-session accounts (HttpOnly, Secure in production)
- **Tests:** pytest + httpx (backend), Vitest (frontend), Playwright (e2e)

## 5. Architecture

```text
frontend/   React SPA — pages for datasets, profile, quality rules, anomalies
backend/    FastAPI app — REST API under /api, SQLite via SQLAlchemy,
            pandas for profiling/validation/anomaly workloads
```

The FastAPI app serves the built frontend (`frontend/dist`) directly, so production is a single process. Uploaded files and derived artifacts live under `backend/data/`; the metadata database is `backend/dataguard.db`.

## 6. Repository structure

```text
backend/app/        FastAPI application (api routes, services, models, core config)
backend/tests/      pytest suite (auth, datasets, validation)
frontend/src/       React pages, components, services
frontend/tests/     Vitest + Playwright e2e tests
scripts/            Windows dev helpers (start/stop/test)
docs/               Documentation
DEPLOYMENT.md       Deployment guide and environment reference
Dockerfile          Container build
.github/workflows/  CI (backend tests, frontend checks, e2e)
```

## 7. Local setup

Requirements: Node.js 20+, Python 3.11+ (3.13 supported).

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..\frontend
npm install
```

Windows helper scripts (`scripts\start-backend.bat`, `scripts\start-frontend.bat`, `scripts\start-all.bat`) automate this.

## 8. Environment variables

See `.env.example`. All are optional for local development; prefix is `DATAGUARD_`:

- `DATAGUARD_DATABASE_URL` — SQLite URL (default `sqlite:///./dataguard.db`)
- `DATAGUARD_DATA_DIRECTORY` — uploads/artifacts directory
- `DATAGUARD_FRONTEND_DIST` — path to built frontend
- `DATAGUARD_CORS_ORIGINS` — allowed origins (JSON list or comma string)
- `DATAGUARD_BACKEND_HOST` / `DATAGUARD_BACKEND_PORT` — bind address/port
- `DATAGUARD_MAX_UPLOAD_SIZE_BYTES`, `DATAGUARD_MAX_DATASET_ROWS` — resource limits
- `DATAGUARD_COOKIE_SECURE`, `DATAGUARD_SESSION_TTL_DAYS` — session hardening
- `VITE_API_BASE_URL` — optional frontend API override

No secrets are required or committed.

## 9. Running the application

```powershell
cd backend && .venv\Scripts\python -m uvicorn app.main:app --reload
cd frontend && npm run dev
```

Or build for production: `cd frontend && npm run build`, then run uvicorn — the backend serves `frontend/dist` automatically.

## 10. Running tests

```bat
scripts\run-backend-tests.bat     :: pytest suite
scripts\run-frontend-checks.bat   :: lint/typecheck/vitest
scripts\run-playwright.bat        :: e2e tests
```

Backend tests run with `cd backend && .venv\Scripts\python -m pytest`.

## 11. Security and data handling

- Accounts use hashed passwords and opaque session tokens in HttpOnly cookies
- Every query is scoped to the authenticated owner — users cannot read or modify each other's datasets, rules, or results
- Uploads are size- and row-capped; file types restricted to `.csv`/`.xlsx`
- Generic error responses; no stack traces or internals exposed
- Data stays in SQLite files on the host — no third-party services

## 12. Live demo

https://dataguard.scythe3d.hackclub.app — visitors can explore immediately; creating an account enables saving datasets.

## 13. Screenshots

![Datasets workspace](docs/screenshots/datasets.png)
![Dataset profile](docs/screenshots/dataset-profile.png)
![Validation rules](docs/screenshots/dataset-quality.png)
![Anomaly detection](docs/screenshots/dataset-anomalies.png)

## 14. Known limitations

- Single-process deployment; very large files are capped (50 MB / 100k rows) to protect shared hosting resources
- SQLite storage — fine for portfolio scale, not for multi-GB datasets
- Anomaly methods are univariate statistical detectors, not ML models
