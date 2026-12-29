# DataGuard

DataGuard is a local-first, Windows-friendly data quality application. It supports dataset import and profiling, a validation rule engine, and statistical anomaly detection: users define per-column rules (required, unique, type, numeric range, length, allowed values, regex pattern, date range, email, whitespace), configure statistical detectors (IQR, z-score, modified z-score, rare-category frequency, date bounds/distance), execute them against imported datasets, inspect every finding with row/column context, and export results as CSV. No accounts, cloud services, or external APIs are required; uploaded file contents and validation results never leave the local machine.

## Project layout

```text
frontend/  React + TypeScript + Vite application
backend/   FastAPI + SQLAlchemy + SQLite API and persistence layer
scripts/   Windows launch and verification helpers
docs/      Project documentation
```

## Requirements

- Windows 10/11
- Node.js 20+ and npm
- Python 3.11+ (Python 3.13 is supported)

Dependencies are installed locally. After installation, the application does not require internet access for core local operation.

## First-time setup

From PowerShell in the project root:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..\frontend
npm install
npx playwright install chromium
```

Or use the Windows scripts:

```bat
scripts\start-backend.bat
scripts\start-frontend.bat
```

`start-backend.bat` creates the virtual environment and installs backend dependencies if needed. `start-frontend.bat` installs frontend dependencies if needed.

For a combined startup experience, run `scripts\start-all.bat` in a terminal window and keep it open while using the app.

## Launch

1. Start the backend in one terminal:

```bat
scripts\start-backend.bat
```

2. Start the frontend in another terminal:

```bat
scripts\start-frontend.bat
```

3. Open <http://127.0.0.1:5173>.

The frontend proxies `/api` requests to the FastAPI backend during development. The health endpoint is available at <http://127.0.0.1:8000/api/health>.

## Dataset import and profiling

Open **Datasets** in the app to import a local `.csv` or `.xlsx` file by file picker or drag-and-drop. Multi-sheet workbooks prompt for a worksheet selection. Each import is parsed locally, profiled, and stored under `backend/data/` with metadata in `backend/dataguard.db`, so datasets survive restarts.

API endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/datasets` | Upload a dataset (multipart `file`, optional `sheet_name`) |
| `GET` | `/api/datasets` | List imported datasets |
| `GET` | `/api/datasets/{id}` | Dataset metadata |
| `GET` | `/api/datasets/{id}/profile` | Full dataset profile |
| `GET` | `/api/datasets/{id}/columns/{index}` | Single column profile |
| `GET` | `/api/datasets/{id}/report` | Download consolidated HTML quality report |
| `DELETE` | `/api/datasets/{id}` | Delete dataset metadata and stored file |

Profiles include row/column counts, memory usage, duplicate rows, missing-cell totals, completeness, inferred column types, numeric statistics (min/max/mean/median/stddev/quartiles), top categorical values, and date ranges with invalid-date counts. Mixed-type columns report counts without meaningless type-specific statistics.

Limits (configurable via `DATAGUARD_` environment variables, see `.env.example`):

- Maximum upload size: 50 MB (`DATAGUARD_MAX_UPLOAD_SIZE_BYTES`)
- Maximum dataset rows: 100,000 (`DATAGUARD_MAX_DATASET_ROWS`)
- Top values per text column: 10 (`DATAGUARD_PROFILE_TOP_VALUES`)

## Validation rules and quality analysis

Open a dataset profile and choose **Data quality** to manage rules and run validations. Rules are defined per column with typed configurations validated before saving (including regex compilation checks and bounded pattern/allowed-value sizes). Missing values are skipped by all rules except `required`; `unique` reports duplicates; every other failure is classified as `invalid`.

Validation endpoints (all under `/api/datasets/{dataset_id}`):

| Method | Path | Purpose |
| --- | --- | --- |
| `GET`/`POST` | `/rules` | List/create validation rules |
| `GET`/`PUT`/`DELETE` | `/rules/{rule_id}` | Read, replace, or delete a rule |
| `PATCH` | `/rules/{rule_id}` | Enable or disable a rule (`{"enabled": bool}`) |
| `POST` | `/validations` | Execute all enabled rules, persist a run |
| `GET` | `/validations` | List run history |
| `GET` | `/validations/latest` | Latest run detail (supports filters) |
| `GET` | `/validations/{run_id}` | Run detail with per-rule results and failures |
| `GET` | `/validations/{run_id}/export` | Download failures as CSV |

Run detail supports `column_index`, `rule_id`, `failure_kind` (`missing`, `duplicate`, `invalid`), `search`, `limit`, and `offset` query parameters. The dashboard reports transparent metrics — rules total/evaluated/passed/failed, records evaluated, total failures, and overall pass percentage — with no composite quality score.

Rule and run definitions, per-rule results, and every failure record are persisted in SQLite and survive restarts. Deleting a dataset removes its rules, runs, and failures.

### Supported regular-expression syntax

Pattern rules use Python's `re` syntax with conservative safety restrictions, enforced at save time and again defensively at execution:

- **Allowed:** anchors, character classes, groups (capturing, `(?:...)`, `(?P<name>...)`), lookaheads/lookbehinds, inline flags, alternation, and bounded repeats.
- **Limits:** patterns ≤ 300 characters; explicit repeat bounds ≤ 1000.
- **Rejected:** backreferences (`\1`, `(?P=name)`); repeated groups whose body contains another quantifier or alternation — e.g. `(a+)+`, `(a*)*`, `(a|aa)+`, `(\d+){2,}`; group repeats with upper bounds above 10 when the body is risky; invalid syntax.

Unsafe patterns are rejected with a `400` error explaining the violated restriction, and rules written outside the API still fail closed during execution rather than evaluating the pattern.

## Anomaly detection

Open a dataset profile and choose **Anomalies** to configure statistical detectors per column and run detection locally. Detectors are only offered for column types they support, and every flagged observation stores the row, original value, method, observed statistic, expected bound, a plain-language explanation, and a timestamp. Anomalies are statistical unusualness — not proof of incorrect data — and each method documents its limitations in the UI.

| Method | Applies to | What it flags |
| --- | --- | --- |
| IQR outlier | numeric | Values outside Q1 − k·IQR / Q3 + k·IQR (default k = 1.5) |
| Z-score | numeric | Values beyond a threshold of standard deviations from the mean (default 3σ) |
| Modified Z-score | numeric | Values far from the median in median absolute deviations (default 3.5) |
| Rare category | text/date/boolean/mixed | Values occurring ≤ N times and ≤ P% of the column, once enough rows exist |
| Date anomaly | date/datetime | Dates outside configured bounds or too many days from the dataset median |

Methods that cannot run reliably — too few observations, zero variance, zero MAD, constant columns, insufficient frequency evidence — are recorded as *skipped* with an explanation rather than producing misleading results. Missing values are never flagged.

Anomaly endpoints (all under `/api/datasets/{dataset_id}`):

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/anomaly-methods` | List methods, parameters, and applicable column types |
| `GET`/`POST` | `/anomaly-configs` | List/create detection configurations |
| `GET`/`PUT`/`DELETE` | `/anomaly-configs/{config_id}` | Read, replace, or delete a configuration |
| `PATCH` | `/anomaly-configs/{config_id}` | Enable or disable a configuration |
| `POST` | `/anomaly-runs` | Execute all enabled configurations, persist a run |
| `GET` | `/anomaly-runs` | List run history |
| `GET` | `/anomaly-runs/latest` | Latest run detail (supports filters) |
| `GET` | `/anomaly-runs/{run_id}` | Run detail with per-config notes and flagged observations |
| `DELETE` | `/anomaly-runs/{run_id}` | Delete a run and its results |
| `GET` | `/anomaly-runs/{run_id}/export` | Download anomalies as CSV |
| `GET` | `/columns/{column_index}/values` | Column values for the distribution chart |

Run detail supports `column_index`, `method`, `search`, `limit`, and `offset` query parameters. Configurations, runs, per-observation results, and run notes persist in SQLite; deleting a dataset removes all associated anomaly records.

## Reports and export

The dataset profile header offers **Download report**, which returns a single self-contained HTML file (`GET /api/datasets/{id}/report`) containing dataset metadata, the column profile, the latest (or explicitly selected via `validation_run_id`/`anomaly_run_id`) validation and anomaly runs, method explanations and limitations, and up to 500 rows per findings table. It uses no external assets or scripts and can be printed to PDF from any browser.

Detailed CSV exports are available per run:

- `GET /api/datasets/{id}/validations/{run_id}/export` — every validation failure.
- `GET /api/datasets/{id}/anomaly-runs/{run_id}/export` — every flagged observation.

Both exports include dataset/run identifiers, row numbers, original values, methods/rules, and explanations. Cells beginning with spreadsheet-formula characters (`=`, `+`, `-`, `@`, tab, CR) are prefixed with a quote so exports cannot execute formulas when opened in Excel or Sheets.

## Configuration

Copy `.env.example` to `.env` if you need to override defaults. Environment variables use the `DATAGUARD_` prefix for backend settings. No secrets are required for local operation.

Important defaults:

- Backend binds to `127.0.0.1:8000` (localhost only).
- Frontend binds to `127.0.0.1:5173` (localhost only).
- SQLite database defaults to `backend/dataguard.db` when the backend is started from the backend directory.
- Dataset files are stored under `backend/data/files/` with UUID names; temporary uploads under `backend/data/tmp/` are deleted after each import.
- CORS is limited to the local Vite origins (`http://127.0.0.1:5173`, `http://localhost:5173`).

To change the data location, set `DATAGUARD_DATA_DIRECTORY` in `.env` or the environment before starting the backend. The directory is created automatically and must remain writable.

## Shutdown

Press `Ctrl+C` in each server terminal, or run `scripts\stop-all.bat` to stop whatever is listening on ports 8000 and 5173. Local data (database and uploaded files) is preserved; only delete `backend/data/` and `backend/dataguard.db` if you intentionally want to remove all datasets and history.

## Troubleshooting

- **"Backend unavailable" on the Overview page** — the backend is not running or crashed. Start it with `scripts\start-backend.bat` and check the terminal for errors; the health endpoint is `http://127.0.0.1:8000/api/health`.
- **Port already in use** — another process holds 8000 or 5173. Run `scripts\stop-all.bat`, or change `DATAGUARD_BACKEND_PORT` / the Vite port and update `cors_origins` accordingly.
- **Upload rejected as too large / too many rows** — limits are 50 MB and 100,000 rows by default; adjust `DATAGUARD_MAX_UPLOAD_SIZE_BYTES` and `DATAGUARD_MAX_DATASET_ROWS` in `.env`.
- **XLSX asks for a worksheet** — workbooks with multiple sheets require selecting one; single-sheet workbooks import directly.
- **Weird characters in CSV previews** — the importer detects UTF-8/UTF-16/CP1252/Latin-1 and common delimiters; very unusual encodings may need re-saving as UTF-8.

## Verification commands

## Verification commands

Backend tests:

```bat
scripts\run-backend-tests.bat
```

Frontend typecheck, lint, and unit test:

```bat
scripts\run-frontend-checks.bat
```

Playwright smoke test:

```bat
scripts\run-playwright.bat
```

## Architecture

The frontend is a React Router application. `src/services/api.ts` is the only frontend module that performs HTTP requests; UI components consume typed responses. Vite proxies `/api` during development so the browser does not need CORS exceptions in the default setup, while FastAPI still configures explicit local CORS origins for direct API access.

The backend uses FastAPI with a layered structure: `api/routes` handles HTTP, `schemas` defines API contracts, `services` contains file validation/import (`dataset_files`, `uploads`), dataset persistence (`datasets`), profiling (`profiling`), rule configuration (`rules`), the validation engine (`validation`), anomaly detection (`anomaly_methods`, `anomalies`), report generation (`report`), CSV export safety (`exports`), and serialization (`serializers`), `models` contains SQLAlchemy persistence models, and `database` owns engine/session initialization. SQLite stores dataset metadata, rule and detector definitions, run summaries, failures, and anomaly results; file contents live in the application-managed data directory with UUID-based storage names. Pydantic settings provide environment-based configuration with safe local defaults.

## Dependencies and purposes

### Frontend

- `react`, `react-dom`: UI runtime.
- `react-router-dom`: client-side navigation foundation.
- `plotly.js-dist-min`: local chart rendering for anomaly distributions.
- `typescript`, `vite`, `@vitejs/plugin-react`: typed build and development server.
- `eslint`, `typescript-eslint`, `eslint-plugin-react-hooks`, `globals`: frontend linting.
- `vitest`: unit testing.
- `@playwright/test`: browser smoke and future end-to-end tests.
- `@types/*`: TypeScript declarations.

### Backend

- `fastapi`: HTTP API framework.
- `uvicorn`: ASGI server.
- `pydantic`, `pydantic-settings`: validation and environment configuration.
- `sqlalchemy`: ORM/database abstraction over SQLite.
- `pandas`: local dataset parsing and profiling.
- `openpyxl`: XLSX worksheet reading.
- `python-multipart`: multipart upload handling.
- `pytest`, `httpx`: backend testing and TestClient transport.

## Current status

All planned phases complete. DataGuard provides CSV/XLSX import with worksheet selection, local profiling, a dataset library with unified analysis activity, ten validation rule types with persisted run history and failure inspection, five statistical anomaly detection methods with per-column configuration and run history, a Plotly distribution chart, per-run CSV exports hardened against spreadsheet formula injection, and a consolidated self-contained HTML quality report. Automated recommendations, composite quality scoring, and remediation features are intentionally not implemented.

## Accounts, security, and deployment

The app requires sign-in: visitors can use the instant demo workspace or create an account. All user data is isolated per account on the server. See [DEPLOYMENT.md](DEPLOYMENT.md) for production deployment, environment variables, backups, and operations.
