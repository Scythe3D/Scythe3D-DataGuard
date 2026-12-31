"""ML anomaly scan endpoint (optional, on-demand)."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import require_dataset_access
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.dataset import Dataset
from app.services.datasets import DatasetService
from app.services.errors import DatasetFileError, DatasetNotFoundError
from app.services.ml_anomalies import MLAnomalyError, score_dataset

router = APIRouter(dependencies=[Depends(require_dataset_access)])


class MLScanRequest(BaseModel):
    n_estimators: int = Field(default=100, ge=10, le=500)
    top_k: int = Field(default=50, ge=1, le=200)


@router.post("/ml-scan")
def ml_scan(
    dataset_id: str,
    payload: MLScanRequest,
    request: Request,
    _dataset: Dataset = Depends(require_dataset_access),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    service = DatasetService(settings)
    try:
        dataset = service.get_dataset(db, dataset_id)
        frame, _names = service.load_frame(dataset)
        result = score_dataset(frame, n_estimators=payload.n_estimators, top_k=payload.top_k)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetFileError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except MLAnomalyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    request.state.ml_scan = True  # marker for request logging/tests
    return result
