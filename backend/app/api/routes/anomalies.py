import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import check_rate_limit, get_current_user, require_dataset_access
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.schemas.anomaly import (
    AnomalyConfigCreate,
    AnomalyConfigListResponse,
    AnomalyConfigOut,
    AnomalyConfigToggle,
    AnomalyConfigUpdate,
    AnomalyRunDetail,
    AnomalyRunListResponse,
    MethodListResponse,
)
from app.services.anomalies import AnomalyService, config_out, run_summary
from app.services.anomaly_methods import METHOD_SPECS, method_descriptor
from app.services.exports import safe_csv_cell
from app.services.errors import (
    AnomalyConfigConflictError,
    AnomalyConfigNotFoundError,
    AnomalyRunNotFoundError,
    DatasetNotFoundError,
    DatasetFileError,
    RuleConfigError,
)

router = APIRouter(dependencies=[Depends(require_dataset_access)])


def _configs_out(service: AnomalyService, db: Session, dataset_id: str, configs) -> list[AnomalyConfigOut]:
    from app.services.rules import column_names_for

    column_names = column_names_for(service.datasets.get_dataset(db, dataset_id))
    types = service.inferred_types(db, dataset_id, [config.column_index for config in configs])
    return [AnomalyConfigOut(**config_out(config, column_names, types)) for config in configs]


@router.get("/anomaly-methods", response_model=MethodListResponse)
def list_methods(dataset_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    AnomalyService(settings).datasets.get_dataset(db, dataset_id)
    return MethodListResponse(methods=[method_descriptor(name) for name in METHOD_SPECS])


@router.get("/anomaly-configs", response_model=AnomalyConfigListResponse)
def list_configs(dataset_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    service = AnomalyService(settings)
    try:
        configs = service.list_configs(db, dataset_id)
        return AnomalyConfigListResponse(configs=_configs_out(service, db, dataset_id, configs))
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/anomaly-configs", response_model=AnomalyConfigOut, status_code=201)
def create_config(
    dataset_id: str,
    payload: AnomalyConfigCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    service = AnomalyService(settings)
    try:
        config = service.create_config(
            db,
            dataset_id,
            column_index=payload.column_index,
            method=payload.method,
            params=payload.params,
            enabled=payload.enabled,
        )
        return _configs_out(service, db, dataset_id, [config])[0]
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyConfigConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuleConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/anomaly-configs/{config_id}", response_model=AnomalyConfigOut)
def get_config(dataset_id: str, config_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    service = AnomalyService(settings)
    try:
        return _configs_out(service, db, dataset_id, [service.get_config(db, dataset_id, config_id)])[0]
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/anomaly-configs/{config_id}", response_model=AnomalyConfigOut)
def update_config(
    dataset_id: str,
    config_id: str,
    payload: AnomalyConfigUpdate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    service = AnomalyService(settings)
    try:
        config = service.update_config(
            db,
            dataset_id,
            config_id,
            column_index=payload.column_index,
            method=payload.method,
            params=payload.params,
            enabled=payload.enabled,
        )
        return _configs_out(service, db, dataset_id, [config])[0]
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyConfigConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuleConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/anomaly-configs/{config_id}", response_model=AnomalyConfigOut)
def toggle_config(
    dataset_id: str,
    config_id: str,
    payload: AnomalyConfigToggle,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    service = AnomalyService(settings)
    try:
        config = service.set_enabled(db, dataset_id, config_id, payload.enabled)
        return _configs_out(service, db, dataset_id, [config])[0]
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/anomaly-configs/{config_id}", status_code=204)
def delete_config(dataset_id: str, config_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    service = AnomalyService(settings)
    try:
        service.delete_config(db, dataset_id, config_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/anomaly-runs", response_model=AnomalyRunDetail, status_code=201)
def run_detection(
    dataset_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user=Depends(get_current_user),
):
    check_rate_limit("run", user.id, settings.run_rate_limit_per_hour, 3600)
    service = AnomalyService(settings)
    try:
        run = service.run_detection(db, dataset_id)
        return service.run_detail(db, dataset_id, run.id, limit=200)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetFileError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/anomaly-runs", response_model=AnomalyRunListResponse)
def list_runs(dataset_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    service = AnomalyService(settings)
    try:
        return AnomalyRunListResponse(runs=[run_summary(run) for run in service.list_runs(db, dataset_id)])
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/anomaly-runs/latest", response_model=AnomalyRunDetail)
def latest_run(
    dataset_id: str,
    column_index: int | None = Query(default=None, ge=0),
    method: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    return _run_detail_or_error(dataset_id, "latest", column_index, method, search, limit, offset, db, settings)


@router.get("/anomaly-runs/{run_id}", response_model=AnomalyRunDetail)
def get_run_detail(
    dataset_id: str,
    run_id: str,
    column_index: int | None = Query(default=None, ge=0),
    method: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    return _run_detail_or_error(dataset_id, run_id, column_index, method, search, limit, offset, db, settings)


@router.delete("/anomaly-runs/{run_id}", status_code=204)
def delete_run(dataset_id: str, run_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    service = AnomalyService(settings)
    try:
        service.delete_run(db, dataset_id, run_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyRunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/anomaly-runs/{run_id}/export")
def export_run(dataset_id: str, run_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    service = AnomalyService(settings)
    try:
        rows = service.export_rows(db, dataset_id, run_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyRunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "dataset_id",
            "run_id",
            "column_name",
            "row_number",
            "original_value",
            "method",
            "observed_value",
            "expected",
            "explanation",
            "detected_at",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                dataset_id,
                run_id,
                safe_csv_cell(row.column_name),
                row.row_index + 1,
                safe_csv_cell(row.original_value),
                safe_csv_cell(row.method),
                safe_csv_cell(row.observed_value),
                safe_csv_cell(row.expected),
                safe_csv_cell(row.explanation),
                row.detected_at,
            ]
        )
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="dataguard-anomalies-{run_id}.csv"'},
    )


@router.get("/columns/{column_index}/values")
def column_values(
    dataset_id: str,
    column_index: int,
    limit: int = Query(default=5000, ge=100, le=20000),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    service = AnomalyService(settings)
    try:
        return service.column_values(db, dataset_id, column_index, limit=limit)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetFileError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def _run_detail_or_error(
    dataset_id: str,
    run_id: str,
    column_index: int | None,
    method: str | None,
    search: str | None,
    limit: int,
    offset: int,
    db: Session,
    settings: Settings,
) -> AnomalyRunDetail:
    service = AnomalyService(settings)
    actual_run_id = run_id
    try:
        if run_id == "latest":
            actual_run_id = service.latest_run(db, dataset_id).id
        return AnomalyRunDetail(**service.run_detail(
            db,
            dataset_id,
            actual_run_id,
            column_index=column_index,
            method=method,
            search=search,
            limit=limit,
            offset=offset,
        ))
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyRunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
