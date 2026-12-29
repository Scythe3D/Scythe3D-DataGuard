from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.health import HealthCheck
from app.schemas.health import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> HealthResponse:
    db.add(HealthCheck(status="ok", checked_at=datetime.now(timezone.utc).isoformat()))
    db.commit()
    return HealthResponse(status="ok", service="DataGuard API", version=settings.app_version, database="sqlite")
