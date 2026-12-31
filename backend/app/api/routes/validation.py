import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import check_rate_limit, get_current_user, require_dataset_access
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.schemas.validation import (
    RuleCreate,
    RuleListResponse,
    RuleOut,
    RuleToggle,
    RuleUpdate,
    RunDetail,
    RunListResponse,
)
from app.services.errors import (
    DatasetNotFoundError,
    RuleConfigError,
    RuleNotFoundError,
    ValidationRunNotFoundError,
)
from app.services.exports import safe_csv_cell
from app.services.rules import RuleService, column_names_for, rule_config
from app.services.validation import ValidationEngine, run_summary

router = APIRouter(dependencies=[Depends(require_dataset_access)])
_FAILURE_KINDS = {"missing", "duplicate", "invalid"}


def _rule_out(rule, column_names: list[str]) -> RuleOut:
    name = column_names[rule.column_index] if 0 <= rule.column_index < len(column_names) else None
    return RuleOut(
        id=rule.id,
        dataset_id=rule.dataset_id,
        name=rule.name,
        description=rule.description,
        rule_type=rule.rule_type,
        column_index=rule.column_index,
        column_name=name,
        config=rule_config(rule),
        enabled=rule.enabled,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


def _column_names(db: Session, dataset_id: str, service: RuleService) -> list[str]:
    dataset = service.datasets.get_dataset(db, dataset_id)
    return column_names_for(dataset)


def _rule_or_404(service: RuleService, db: Session, dataset_id: str, rule_id: str):
    try:
        return service.get_rule(db, dataset_id, rule_id)
    except RuleNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/rules", response_model=RuleListResponse)
def list_rules(dataset_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    service = RuleService(settings)
    try:
        rules = service.list_rules(db, dataset_id)
        names = _column_names(db, dataset_id, service)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return RuleListResponse(rules=[_rule_out(rule, names) for rule in rules])


@router.post("/rules", response_model=RuleOut, status_code=201)
def create_rule(
    dataset_id: str,
    payload: RuleCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    service = RuleService(settings)
    try:
        rule = service.create_rule(
            db,
            dataset_id,
            name=payload.name,
            description=payload.description,
            rule_type=payload.rule_type,
            column_index=payload.column_index,
            config=payload.config,
            enabled=payload.enabled,
        )
        names = _column_names(db, dataset_id, service)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuleConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _rule_out(rule, names)


@router.get("/rules/{rule_id}", response_model=RuleOut)
def get_rule(dataset_id: str, rule_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    service = RuleService(settings)
    try:
        rule = _rule_or_404(service, db, dataset_id, rule_id)
        names = _column_names(db, dataset_id, service)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _rule_out(rule, names)


@router.put("/rules/{rule_id}", response_model=RuleOut)
def update_rule(
    dataset_id: str,
    rule_id: str,
    payload: RuleUpdate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    service = RuleService(settings)
    try:
        rule = service.update_rule(
            db,
            dataset_id,
            rule_id,
            name=payload.name,
            description=payload.description,
            rule_type=payload.rule_type,
            column_index=payload.column_index,
            config=payload.config,
            enabled=payload.enabled,
        )
        names = _column_names(db, dataset_id, service)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuleNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuleConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _rule_out(rule, names)


@router.patch("/rules/{rule_id}", response_model=RuleOut)
def toggle_rule(
    dataset_id: str,
    rule_id: str,
    payload: RuleToggle,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    service = RuleService(settings)
    try:
        rule = service.set_enabled(db, dataset_id, rule_id, payload.enabled)
        names = _column_names(db, dataset_id, service)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuleNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _rule_out(rule, names)


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(dataset_id: str, rule_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    service = RuleService(settings)
    try:
        service.delete_rule(db, dataset_id, rule_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuleNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/validations", response_model=RunDetail, status_code=201)
def run_validation(
    dataset_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user=Depends(get_current_user),
):
    check_rate_limit("run", user.id, settings.run_rate_limit_per_hour, 3600)
    engine = ValidationEngine(settings)
    try:
        run = engine.run(db, dataset_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return engine.run_detail(db, dataset_id, run.id, limit=200)


@router.get("/validations", response_model=RunListResponse)
def list_runs(dataset_id: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    engine = ValidationEngine(settings)
    try:
        runs = engine.list_runs(db, dataset_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return RunListResponse(runs=[run_summary(run) for run in runs])


@router.get("/validations/latest", response_model=RunDetail)
def latest_run(
    dataset_id: str,
    column_index: int | None = Query(default=None, ge=0),
    rule_id: str | None = Query(default=None),
    failure_kind: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    return _run_detail_or_error(dataset_id, "latest", column_index, rule_id, failure_kind, search, limit, offset, db, settings)


@router.get("/validations/{run_id}", response_model=RunDetail)
def get_run_detail(
    dataset_id: str,
    run_id: str,
    column_index: int | None = Query(default=None, ge=0),
    rule_id: str | None = Query(default=None),
    failure_kind: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    return _run_detail_or_error(dataset_id, run_id, column_index, rule_id, failure_kind, search, limit, offset, db, settings)


@router.get("/validations/{run_id}/export")
def export_run(
    dataset_id: str,
    run_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    engine = ValidationEngine(settings)
    try:
        rows = engine.export_rows(db, dataset_id, run_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["dataset_id", "rule_name", "column_name", "row_number", "original_value", "failure_reason"])
    for row in rows:
        writer.writerow(
            [
                dataset_id,
                safe_csv_cell(row.rule_name),
                safe_csv_cell(row.column_name),
                row.row_index + 1,
                safe_csv_cell(row.original_value),
                safe_csv_cell(row.failure_reason),
            ]
        )
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="dataguard-validation-{run_id}.csv"'},
    )


def _run_detail_or_error(
    dataset_id: str,
    run_id: str,
    column_index: int | None,
    rule_id: str | None,
    failure_kind: str | None,
    search: str | None,
    limit: int,
    offset: int,
    db: Session,
    settings: Settings,
) -> RunDetail:
    if failure_kind is not None and failure_kind not in _FAILURE_KINDS:
        raise HTTPException(status_code=400, detail="failure_kind must be one of: missing, duplicate, invalid.")
    engine = ValidationEngine(settings)
    actual_run_id = run_id
    try:
        if run_id == "latest":
            actual_run_id = engine.latest_run(db, dataset_id).id
        return engine.run_detail(
            db,
            dataset_id,
            actual_run_id,
            column_index=column_index,
            rule_id=rule_id,
            failure_kind=failure_kind,
            search=search,
            limit=limit,
            offset=offset,
        )
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
