# DataGuard — Deployment & Operations

## Architecture

Single-container application: the FastAPI backend serves both `/api/*` and the
built React SPA (when `DATAGUARD_FRONTEND_DIST` points at a directory containing
`index.html`). All persistent state lives under one data directory:

- `dataguard.db` — users, sessions, datasets, rules, runs, findings (SQLite, via `DATAGUARD_DATABASE_URL`)
- `data/files/` — uploaded CSV/XLSX payloads
- `data/tmp/` — transient profiling artifacts

User isolation is enforced server-side: every dataset-scoped route resolves the
session user and only returns rows/files owned by that user.

## Prerequisites

- Python 3.12+, Node.js 22+ (local development)
- Docker + Docker Compose, **or** a Fly.io account (`flyctl`)

## Local development

```bash
# Backend (port 8000)
cd backend
python -m venv .venv && .venv\Scripts\activate   # or source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Frontend (port 5173, proxies /api -> 127.0.0.1:8000)
cd frontend
npm ci
npm run dev
```

## Environment variables

See `.env.example`. Key production settings:

| Variable | Purpose |
|---|---|
| `DATAGUARD_DATABASE_URL` | SQLite URL for metadata (default `sqlite:///./dataguard.db`) |
| `DATAGUARD_DATA_DIRECTORY` | Upload/profiling storage root |
| `DATAGUARD_FRONTEND_DIST` | Built SPA directory served at `/` |
| `DATAGUARD_COOKIE_SECURE` | `true` behind HTTPS (Fly.io sets this) |
| `DATAGUARD_CORS_ORIGINS` | Comma-separated extra origins; empty = same-origin only |
| `DATAGUARD_SESSION_TTL_DAYS` | Session lifetime (default 30) |
| `DATAGUARD_MAX_UPLOAD_SIZE_BYTES` / `DATAGUARD_MAX_DATASET_ROWS` | Upload limits |
| `DATAGUARD_MAX_DATASETS_PER_USER` / `DATAGUARD_MAX_USER_STORAGE_BYTES` | Per-user quotas (0 disables) |
| `DATAGUARD_UPLOAD_RATE_LIMIT_PER_HOUR` / `DATAGUARD_RUN_RATE_LIMIT_PER_HOUR` | Per-user rate limits (0 disables) |
| `DATAGUARD_TMP_MAX_AGE_HOURS` / `DATAGUARD_RESULTS_RETENTION_DAYS` | Cleanup/retention windows |

Maintenance: `python -m app.maintenance --cleanup [--dry-run] [--json]` from `backend/` runs the same idempotent retention job used in tests — schedule it with a systemd timer or cron. See `MAINTENANCE.md` if present, otherwise `.env.example` for all tunables.

No API keys or third-party secrets are required.

## Docker

```bash
docker build -t dataguard .
docker run -p 8000:8000 -v dataguard-data:/data \
  -e DATAGUARD_DATA_DIRECTORY=/data \
  -e DATAGUARD_DATABASE_URL=sqlite:////data/dataguard.db \
  -e DATAGUARD_FRONTEND_DIST=/app/frontend_dist \
  -e DATAGUARD_COOKIE_SECURE=true \
  dataguard
```

Or `docker compose up -d --build` (see `docker-compose.yml`).

## Fly.io deployment

```bash
flyctl auth login
flyctl apps create scythe3d-dataguard   # once
flyctl volumes create dataguard_data --size 1 -r ord   # once
flyctl deploy --remote-only
```

`fly.toml` pins region `ord`, a 512 MB shared CPU machine, a persistent volume at
`/data`, automatic HTTPS, and `auto_stop_machines` so the app scales to zero when
idle (first request after idle takes a few seconds to cold-start).

Health check: `https://<app>.fly.dev/api/health` → `{"status":"ok",...}`

## Backups

Stop the app (or accept a consistent copy while running — SQLite WAL is safe to
copy):

```bash
flyctl ssh console -a scythe3d-dataguard
cd /data && tar czf - dataguard.db data/files data/tmp > /tmp/dataguard-backup.tgz
# download with: flyctl ssh sftp get /tmp/dataguard-backup.tgz ./dataguard-backup.tgz -a scythe3d-dataguard
```

Restore by uploading the archive and extracting into `/data`, then
`flyctl machine restart`.

## Logs & rollback

```bash
flyctl logs -a scythe3d-dataguard
flyctl releases -a scythe3d-dataguard
flyctl deploy --image <previous-image> -a scythe3d-dataguard   # rollback
```

## Security notes

- Passwords are PBKDF2-SHA256 hashed; sessions are random tokens stored hashed.
- Cookies are `HttpOnly`, `SameSite=Lax`, `Secure` in production.
- Auth endpoints are rate-limited per IP.
- Uploads are validated by extension/content sniffing, size-capped, and stored
  outside the web root; dataset file paths are resolved with traversal guards.
- Remaining risk: single-node SQLite — fine for a portfolio workload; migrate to
  Postgres + object storage if traffic grows.

## Production hosting (serv00)

This app is served in production from a shared serv00.com account (free tier, no payment method) at `https://<login>.serv00.net/dataguard/`. All three Scythe3D apps run inside one gateway process that mounts this backend under `/dataguard`; see the `serv00-gateway` bundle README for the full setup, updates, and backup procedure. Persistent data lives under `~/scythe3d/data/` on the serv00 account.

The Docker/Fly.io instructions above remain valid alternative deployment paths.
