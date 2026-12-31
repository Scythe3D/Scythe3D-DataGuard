from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import check_rate_limit, get_current_user, require_dataset_access
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.dataset import Dataset
from app.models.user import User
from app.schemas.datasets import ColumnProfile, DatasetListResponse, DatasetProfile, DatasetSummary
from app.services.datasets import DatasetService
from app.services.errors import (
    AnomalyRunNotFoundError,
    DatasetFileError,
    DatasetNotFoundError,
    DatasetValidationError,
    UploadTooLargeError,
    ValidationRunNotFoundError,
    WorksheetSelectionRequired,
    StorageQuotaError,
)
from app.services.profiling import DatasetProfiler
from app.services.report import build_report
from app.services.serializers import dataset_summary
from app.services.uploads import save_upload

router = APIRouter()
_SUPPORTED_EXTENSIONS = {".csv", ".xlsx"}


@router.post("", response_model=DatasetSummary, status_code=201)
async def upload_dataset(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user: User = Depends(get_current_user),
) -> DatasetSummary:
    check_rate_limit("upload", user.id, settings.upload_rate_limit_per_hour, 3600)
    filename = file.filename or "upload"
    if Path(filename).suffix.lower() not in _SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type. Upload a .csv or .xlsx file.")

    service = DatasetService(settings)
    temp_path = None
    try:
        temp_path = await save_upload(file, service.tmp_directory, settings.max_upload_size_bytes)
        dataset = service.import_dataset(
            db,
            temp_path=temp_path,
            original_filename=filename,
            worksheet_name=sheet_name,
            owner_id=user.id,
        )
    except WorksheetSelectionRequired as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "worksheet_selection_required",
                "message": str(exc),
                "sheets": exc.sheets,
            },
        ) from exc
    except UploadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except DatasetValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except StorageQuotaError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except DatasetFileError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return dataset_summary(dataset)


@router.get("", response_model=DatasetListResponse)
def list_datasets(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user: User = Depends(get_current_user),
) -> DatasetListResponse:
    service = DatasetService(settings)
    return DatasetListResponse(datasets=[dataset_summary(dataset) for dataset in service.list_datasets(db, owner_id=user.id)])


@router.get("/{dataset_id}/profile", response_model=DatasetProfile)
def get_dataset_profile(
    dataset_id: str,
    _dataset: Dataset = Depends(require_dataset_access),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DatasetProfile:
    return _profile_or_error(db, dataset_id, settings)


@router.get("/{dataset_id}/columns/{column_index}", response_model=ColumnProfile)
def get_column_profile(
    dataset_id: str,
    column_index: int,
    _dataset: Dataset = Depends(require_dataset_access),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ColumnProfile:
    profiler = DatasetProfiler(settings)
    try:
        return profiler.column_profile(db, dataset_id, column_index)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetFileError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/{dataset_id}/report")
def get_dataset_report(
    dataset_id: str,
    validation_run_id: str | None = Query(default=None),
    anomaly_run_id: str | None = Query(default=None),
    _dataset: Dataset = Depends(require_dataset_access),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    try:
        html, filename = build_report(
            db,
            dataset_id,
            validation_run_id=validation_run_id,
            anomaly_run_id=anomaly_run_id,
            settings=settings,
        )
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Validation run not found: {exc}") from exc
    except AnomalyRunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Anomaly run not found: {exc}") from exc
    except DatasetFileError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return HTMLResponse(
        content=html,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{dataset_id}", response_model=DatasetSummary)
def get_dataset(
    dataset_id: str,
    _dataset: Dataset = Depends(require_dataset_access),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DatasetSummary:
    try:
        return dataset_summary(DatasetService(settings).get_dataset(db, dataset_id))
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(
    dataset_id: str,
    _dataset: Dataset = Depends(require_dataset_access),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    try:
        DatasetService(settings).delete_dataset(db, dataset_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetFileError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def _profile_or_error(db: Session, dataset_id: str, settings: Settings) -> DatasetProfile:
    profiler = DatasetProfiler(settings)
    try:
        return profiler.profile(db, dataset_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetFileError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
