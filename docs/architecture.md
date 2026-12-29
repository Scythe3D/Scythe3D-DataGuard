# Architecture

DataGuard separates the browser UI from local backend processing.

```text
Browser (React + TypeScript)
  -> Vite dev server /api proxy
    -> FastAPI routes
      -> Pydantic schemas
      -> service layer (later phases)
      -> SQLAlchemy models
        -> SQLite
```

The frontend keeps API communication in `src/services` and renders typed domain data. The backend keeps HTTP concerns in `app/api`, contracts in `app/schemas`, persistence in `app/database` and `app/models`, and future analysis logic in `app/services`. This boundary allows profiling and validation work to remain testable independently of the UI.

Configuration is environment-driven with safe local defaults. SQLite is the Phase 1 persistence store because it is embedded, requires no service, and is sufficient for local-first operation. Pandas is included now for the planned local profiling pipeline but is not used by Phase 1 features.
