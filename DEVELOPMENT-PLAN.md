# DataGuard Development Plan

## Phase 1 — Project foundation

**Status:** Implemented.

Deliverables:

- React + TypeScript + Vite frontend with application shell and local styling.
- FastAPI backend with settings, logging, request IDs, CORS, SQLite initialization, and centralized exception handling.
- `/api/health` endpoint and typed frontend health check.
- pytest backend test and Playwright smoke test configuration.
- Windows startup and verification scripts.
- README and dependency documentation.

## Phase 2 — Dataset import and profiling

**Status:** Implemented.

Deliverables:

- CSV and XLSX import through the frontend with drag-and-drop, worksheet selection, and explicit error states.
- Backend file validation, size/row limits, encoding and delimiter detection, and safe local storage under an application-managed data directory.
- Dataset metadata persisted in SQLite; uploaded files stored outside the database with UUID-based names.
- Local profiling service: type inference, missing/empty/whitespace counts, uniqueness, numeric statistics, top categorical values, and date ranges.
- Dataset library, dataset overview, column profile table, column detail panel, type distribution, and missing-value summaries in the UI.
- Dataset deletion removing both metadata and stored files.
- Backend pytest coverage and Playwright upload/profile flow coverage.

## Phase 3 — Validation rules and data quality

**Status:** Implemented.

Deliverables:

- Reusable backend validation engine with ten rule types: required, unique, data type, numeric range, length, allowed values, regex pattern, date range, email, and whitespace.
- Rule CRUD with per-column targeting, typed configuration validation (including regex compilation and bounded pattern/value sizes), naming, descriptions, and enable/disable toggles.
- Rule execution persisting run summaries, per-rule results, and every failure record (row, column, original value, kind, reason) in SQLite.
- Quality dashboard with transparent metrics (rules passed/failed, records evaluated, failures, pass percentage) — no composite score.
- Failure inspection with column/rule/kind filters and search, plus CSV export.
- Dataset deletion cascades to rules, runs, and failures.
- Backend pytest coverage for every rule type and flow; Playwright coverage for the create → run → inspect → export flow.

## Phase 3.1 — Regex safety hardening

**Status:** Implemented.

Deliverables:

- Conservative regex policy rejecting catastrophic-backtracking constructs (nested/ambiguous quantified groups, backreferences, excessive bounds) at save time and defensively at execution.
- Documented supported syntax and 48 dedicated safety tests.

## Phase 4 — Statistical anomaly detection

**Status:** Implemented.

Deliverables:

- Per-column detector configuration (IQR, z-score, modified z-score, frequency, date bounds/distance) restricted to compatible inferred types.
- Persisted runs with per-observation results, explanations, skip notes, run history, and deletion.
- Dedicated anomaly workspace with filters, search, CSV export, and a Plotly distribution chart.
- Dataset deletion cascades to anomaly configs, runs, and results.
- Backend pytest coverage for every method and flow; Playwright coverage for the configure → run → inspect → export flow.

## Phase 5 — Integration, reliability, and release readiness

**Status:** Implemented.

Deliverables:

- Unified dataset overview: profile metrics plus a recent-analysis-activity panel summarizing latest validation and anomaly runs with links into each workspace.
- Consolidated self-contained HTML quality report (`GET /api/datasets/{id}/report`) with dataset metadata, column profile, selected or latest validation/anomaly runs, method explanations and limitations; optional run selection via query parameters.
- CSV export hardening against spreadsheet formula injection across validation and anomaly exports.
- Performance audit at the 100,000-row limit; ISO fast-path date parsing for per-cell rule evaluation.
- Security audit of uploads, path handling, cascades, API validation, exports, regex safety, CORS, and temp-file cleanup.
- Windows shutdown script, troubleshooting documentation, and full README refresh.
- Complete regression: backend pytest, frontend Vitest/ESLint/typecheck/build, and Playwright suites.

Deferred intentionally: automated recommendations, composite quality scoring, and remediation features.

## Engineering principles

- Keep all core processing local and offline after dependency installation.
- Prefer small, typed interfaces between frontend and backend.
- Add tests with each behavior change.
- Avoid cloud dependencies, accounts, and paid services.
- Keep SQLite suitable for local single-user operation; introduce a more robust database only if a demonstrated need arises.
