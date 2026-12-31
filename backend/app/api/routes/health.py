from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import metrics
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.health import HealthCheck
from app.schemas.health import HealthResponse
from app.services.maintenance import storage_report

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> HealthResponse:
    db.add(HealthCheck(status="ok", checked_at=datetime.now(timezone.utc).isoformat()))
    db.commit()
    storage = storage_report(settings, db)
    return HealthResponse(
        status="ok",
        service="DataGuard API",
        version=settings.app_version,
        database="sqlite",
        uptime_seconds=round(metrics.uptime_seconds(), 1),
        data_bytes=storage["data_bytes"],
    )


@router.get("/health/deep")
def health_deep(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    checks: dict[str, str] = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"
    storage = storage_report(settings, db)
    checks["storage"] = "ok" if storage["data_bytes"] >= 0 else "error"
    status = "ok" if all(value == "ok" for value in checks.values()) else "degraded"
    return {
        "status": status,
        "service": "DataGuard API",
        "version": settings.app_version,
        "uptime_seconds": round(metrics.uptime_seconds(), 1),
        "checks": checks,
        "storage": storage,
    }


@router.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> str:
    storage = storage_report(settings, db)
    gauges = {
        "dataguard_storage_data_bytes": float(storage["data_bytes"]),
        "dataguard_storage_tmp_bytes": float(storage["tmp_bytes"]),
        "dataguard_datasets_total": float(storage["datasets"]),
    }
    return metrics.render_prometheus(gauges)
