from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.api.routes import anomalies, auth, datasets, health, ml, validation
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware, RequestLoggingMiddleware, SecurityHeadersMiddleware
from app.database.session import init_db


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    init_db()

    app = FastAPI(title="DataGuard API", version=settings.app_version)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.include_router(health.router, prefix="/api")
    app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
    app.include_router(datasets.router, prefix="/api/datasets", tags=["datasets"])
    app.include_router(validation.router, prefix="/api/datasets/{dataset_id}", tags=["validation"])
    app.include_router(anomalies.router, prefix="/api/datasets/{dataset_id}", tags=["anomalies"])
    app.include_router(ml.router, prefix="/api/datasets/{dataset_id}", tags=["ml"])

    frontend_dist = settings.frontend_dist
    if frontend_dist.is_dir() and (frontend_dist / "index.html").is_file():
        dist_root = frontend_dist.resolve()

        @app.get("/{full_path:path}", include_in_schema=False, response_model=None)
        async def spa_fallback(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not found."})
            candidate = (dist_root / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(dist_root):
                return FileResponse(candidate)
            return FileResponse(dist_root / "index.html")

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected error occurred.", "request_id": getattr(request.state, "request_id", None)},
        )

    return app


app = create_app()
