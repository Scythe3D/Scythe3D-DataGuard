import json
from collections import defaultdict
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.anomaly import AnomalyConfig, AnomalyResult, AnomalyRun
from app.schemas.anomaly import AnomalyRunSummary, AnomalyResultOut, ConfigRunNote
from app.services.anomaly_methods import (
    METHOD_SPECS,
    compatible_methods,
    evaluate_method,
    validate_method_params,
)
from app.services.datasets import DatasetService
from app.services.errors import (
    AnomalyConfigConflictError,
    AnomalyConfigNotFoundError,
    AnomalyRunNotFoundError,
    DatasetNotFoundError,
    RuleConfigError,
)
from app.services.profiling import _to_text, build_column_profile
from app.services.rules import column_names_for


class AnomalyService:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.datasets = DatasetService(self.settings)

    # ---------- configuration ----------

    def list_configs(self, db: Session, dataset_id: str) -> list[AnomalyConfig]:
        self.datasets.get_dataset(db, dataset_id)
        return (
            db.query(AnomalyConfig)
            .filter(AnomalyConfig.dataset_id == dataset_id)
            .order_by(AnomalyConfig.created_at.asc(), AnomalyConfig.id.asc())
            .all()
        )

    def get_config(self, db: Session, dataset_id: str, config_id: str) -> AnomalyConfig:
        self.datasets.get_dataset(db, dataset_id)
        config = db.get(AnomalyConfig, config_id)
        if config is None or config.dataset_id != dataset_id:
            raise AnomalyConfigNotFoundError("Anomaly configuration not found.")
        return config

    def column_inferred_type(self, db: Session, dataset_id: str, column_index: int) -> str:
        dataset = self.datasets.get_dataset(db, dataset_id)
        if column_index >= len(column_names_for(dataset)):
            raise RuleConfigError(f"Column index {column_index} is out of range for this dataset.")
        types = self.inferred_types(db, dataset_id, [column_index])
        return types[column_index]

    def inferred_types(self, db: Session, dataset_id: str, column_indexes: list[int]) -> dict[int, str]:
        dataset = self.datasets.get_dataset(db, dataset_id)
        column_names = column_names_for(dataset)
        wanted = sorted({index for index in column_indexes if 0 <= index < len(column_names)})
        if not wanted:
            return {}
        frame, names = self.datasets.load_frame(dataset)
        return {
            index: build_column_profile(frame, names, index, top_values_limit=1).inferred_type
            for index in wanted
        }

    def _validate_config(self, db: Session, dataset_id: str, column_index: int, method: str, params: dict) -> dict:
        inferred_type = self.column_inferred_type(db, dataset_id, column_index)
        if method not in METHOD_SPECS:
            raise RuleConfigError(f"Unknown detection method '{method}'.")
        if inferred_type not in METHOD_SPECS[method]["applicable_types"]:
            raise RuleConfigError(
                f"Method '{method}' is not applicable to a '{inferred_type}' column. "
                f"Compatible methods: {', '.join(compatible_methods(inferred_type)) or 'none'}."
            )
        return validate_method_params(method, params)

    def create_config(
        self,
        db: Session,
        dataset_id: str,
        *,
        column_index: int,
        method: str,
        params: dict,
        enabled: bool,
    ) -> AnomalyConfig:
        self.datasets.get_dataset(db, dataset_id)
        normalized = self._validate_config(db, dataset_id, column_index, method, params)
        existing = (
            db.query(AnomalyConfig)
            .filter(
                AnomalyConfig.dataset_id == dataset_id,
                AnomalyConfig.column_index == column_index,
                AnomalyConfig.method == method,
            )
            .first()
        )
        if existing is not None:
            raise AnomalyConfigConflictError(
                "A configuration for this column and method already exists; edit it instead."
            )
        now = _utc_now()
        config = AnomalyConfig(
            id=str(uuid4()),
            dataset_id=dataset_id,
            column_index=column_index,
            method=method,
            params=json.dumps(normalized, ensure_ascii=False),
            enabled=enabled,
            created_at=now,
            updated_at=now,
        )
        db.add(config)
        db.commit()
        db.refresh(config)
        return config

    def update_config(
        self,
        db: Session,
        dataset_id: str,
        config_id: str,
        *,
        column_index: int,
        method: str,
        params: dict,
        enabled: bool,
    ) -> AnomalyConfig:
        config = self.get_config(db, dataset_id, config_id)
        normalized = self._validate_config(db, dataset_id, column_index, method, params)
        duplicate = (
            db.query(AnomalyConfig)
            .filter(
                AnomalyConfig.dataset_id == dataset_id,
                AnomalyConfig.column_index == column_index,
                AnomalyConfig.method == method,
                AnomalyConfig.id != config_id,
            )
            .first()
        )
        if duplicate is not None:
            raise AnomalyConfigConflictError(
                "A configuration for this column and method already exists; edit it instead."
            )
        config.column_index = column_index
        config.method = method
        config.params = json.dumps(normalized, ensure_ascii=False)
        config.enabled = enabled
        config.updated_at = _utc_now()
        db.commit()
        db.refresh(config)
        return config

    def set_enabled(self, db: Session, dataset_id: str, config_id: str, enabled: bool) -> AnomalyConfig:
        config = self.get_config(db, dataset_id, config_id)
        config.enabled = enabled
        config.updated_at = _utc_now()
        db.commit()
        db.refresh(config)
        return config

    def delete_config(self, db: Session, dataset_id: str, config_id: str) -> None:
        config = self.get_config(db, dataset_id, config_id)
        db.delete(config)
        db.commit()

    # ---------- runs ----------

    def run_detection(self, db: Session, dataset_id: str) -> AnomalyRun:
        dataset = self.datasets.get_dataset(db, dataset_id)
        configs = (
            db.query(AnomalyConfig)
            .filter(AnomalyConfig.dataset_id == dataset_id, AnomalyConfig.enabled.is_(True))
            .order_by(AnomalyConfig.created_at.asc(), AnomalyConfig.id.asc())
            .all()
        )
        column_names = column_names_for(dataset)
        started_at = _utc_now()
        run = AnomalyRun(
            id=str(uuid4()),
            dataset_id=dataset_id,
            configs_run=len(configs),
            records_evaluated=int(dataset.row_count),
            started_at=started_at,
            finished_at=started_at,
        )
        db.add(run)

        notes: list[ConfigRunNote] = []
        total_anomalies = 0
        columns_seen: set[int] = set()
        detected_at = _utc_now()

        if configs:
            frame, names = self.datasets.load_frame(dataset)
            by_column: dict[int, list[AnomalyConfig]] = defaultdict(list)
            for config in configs:
                by_column[config.column_index].append(config)

            for column_index, column_configs in by_column.items():
                columns_seen.add(column_index)
                column_name = names[column_index] if 0 <= column_index < len(names) else f"Column {column_index + 1}"
                texts = _column_texts(frame, column_index)
                for config in column_configs:
                    params = _config_params(config)
                    anomalies, note = evaluate_method(config.method, params, texts)
                    # A skip note with zero anomalies means the method did not run;
                    # a note alongside anomalies is informational only.
                    status = "skipped" if note and not anomalies else "completed"
                    notes.append(
                        ConfigRunNote(
                            config_id=config.id,
                            column_index=column_index,
                            column_name=column_name,
                            method=config.method,
                            status=status,
                            note=note,
                            anomalies=len(anomalies),
                        )
                    )
                    for item in anomalies:
                        db.add(
                            AnomalyResult(
                                run_id=run.id,
                                dataset_id=dataset_id,
                                config_id=config.id,
                                column_index=column_index,
                                column_name=column_name,
                                row_index=item["row_index"],
                                original_value=item["original_value"],
                                method=config.method,
                                observed_value=item["observed_value"],
                                expected=item["expected"],
                                explanation=item["explanation"],
                                detected_at=detected_at,
                            )
                        )
                    total_anomalies += len(anomalies)

        run.columns_analyzed = len(columns_seen)
        run.anomalies_found = total_anomalies
        run.config_snapshot = json.dumps(
            [
                {
                    "config_id": note.config_id,
                    "column_index": note.column_index,
                    "column_name": note.column_name,
                    "method": note.method,
                    "status": note.status,
                    "note": note.note,
                    "anomalies": note.anomalies,
                }
                for note in notes
            ],
            ensure_ascii=False,
        )
        run.finished_at = detected_at
        db.commit()
        db.refresh(run)
        return run

    def list_runs(self, db: Session, dataset_id: str) -> list[AnomalyRun]:
        self.datasets.get_dataset(db, dataset_id)
        return (
            db.query(AnomalyRun)
            .filter(AnomalyRun.dataset_id == dataset_id)
            .order_by(AnomalyRun.started_at.desc(), AnomalyRun.id.desc())
            .all()
        )

    def get_run(self, db: Session, dataset_id: str, run_id: str) -> AnomalyRun:
        self.datasets.get_dataset(db, dataset_id)
        run = db.get(AnomalyRun, run_id)
        if run is None or run.dataset_id != dataset_id:
            raise AnomalyRunNotFoundError("Anomaly detection run not found.")
        return run

    def latest_run(self, db: Session, dataset_id: str) -> AnomalyRun:
        self.datasets.get_dataset(db, dataset_id)
        run = (
            db.query(AnomalyRun)
            .filter(AnomalyRun.dataset_id == dataset_id)
            .order_by(AnomalyRun.started_at.desc(), AnomalyRun.id.desc())
            .first()
        )
        if run is None:
            raise AnomalyRunNotFoundError("No anomaly detection runs exist for this dataset.")
        return run

    def delete_run(self, db: Session, dataset_id: str, run_id: str) -> None:
        run = self.get_run(db, dataset_id, run_id)
        db.query(AnomalyResult).filter(AnomalyResult.run_id == run.id).delete(synchronize_session=False)
        db.delete(run)
        db.commit()

    def anomalies_query(
        self,
        db: Session,
        run: AnomalyRun,
        *,
        column_index: int | None = None,
        method: str | None = None,
        search: str | None = None,
    ):
        query = db.query(AnomalyResult).filter(AnomalyResult.run_id == run.id)
        if column_index is not None:
            query = query.filter(AnomalyResult.column_index == column_index)
        if method:
            query = query.filter(AnomalyResult.method == method)
        if search:
            like = f"%{search}%"
            query = query.filter(
                (AnomalyResult.original_value.like(like))
                | (AnomalyResult.explanation.like(like))
                | (AnomalyResult.column_name.like(like))
                | (AnomalyResult.observed_value.like(like))
            )
        return query.order_by(AnomalyResult.row_index.asc(), AnomalyResult.id.asc())

    def run_detail(
        self,
        db: Session,
        dataset_id: str,
        run_id: str,
        *,
        column_index: int | None = None,
        method: str | None = None,
        search: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ):
        run = self.get_run(db, dataset_id, run_id)
        query = self.anomalies_query(db, run, column_index=column_index, method=method, search=search)
        total = query.count()
        rows = query.offset(offset).limit(limit).all()
        notes = [ConfigRunNote(**item) for item in json.loads(run.config_snapshot or "[]")]
        return {
            "run": run_summary(run),
            "notes": notes,
            "anomalies": [result_out(row) for row in rows],
            "anomalies_total": total,
            "anomalies_returned": len(rows),
        }

    def export_rows(self, db: Session, dataset_id: str, run_id: str) -> list[AnomalyResult]:
        run = self.get_run(db, dataset_id, run_id)
        return (
            db.query(AnomalyResult)
            .filter(AnomalyResult.run_id == run.id)
            .order_by(AnomalyResult.row_index.asc(), AnomalyResult.id.asc())
            .all()
        )

    def column_values(self, db: Session, dataset_id: str, column_index: int, limit: int = 5000) -> dict:
        dataset = self.datasets.get_dataset(db, dataset_id)
        column_names = column_names_for(dataset)
        if column_index >= len(column_names):
            raise DatasetNotFoundError("Column not found.")
        frame, names = self.datasets.load_frame(dataset)
        if column_index >= frame.shape[1]:
            raise DatasetNotFoundError("Column not found.")
        series = frame.iloc[:, column_index]
        texts = [_to_text(value) for value in series]
        non_missing = [(index, text) for index, text in enumerate(texts) if text is not None and text.strip() != ""]
        total = len(non_missing)
        sampled = total > limit
        if sampled:
            step = total / limit
            non_missing = [non_missing[int(i * step)] for i in range(limit)]
        profile = build_column_profile(frame, names, column_index, top_values_limit=1)
        return {
            "column_index": column_index,
            "column_name": names[column_index] if column_index < len(names) else f"Column {column_index + 1}",
            "inferred_type": profile.inferred_type,
            "values": [text for _, text in non_missing],
            "row_indices": [index for index, _ in non_missing],
            "total_count": total,
            "sampled": sampled,
        }


def _column_texts(frame, column_index: int) -> list[tuple[int, str]]:
    if column_index >= frame.shape[1]:
        return []
    series = frame.iloc[:, column_index]
    entries: list[tuple[int, str]] = []
    for index, value in enumerate(series):
        text = _to_text(value)
        if text is not None and text.strip() != "":
            entries.append((index, text))
    return entries


def _config_params(config: AnomalyConfig) -> dict:
    try:
        value = json.loads(config.params or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def config_out(config: AnomalyConfig, column_names: list[str], inferred_types: dict[int, str] | None = None) -> dict:
    name = column_names[config.column_index] if 0 <= config.column_index < len(column_names) else None
    return {
        "id": config.id,
        "dataset_id": config.dataset_id,
        "column_index": config.column_index,
        "column_name": name,
        "inferred_type": (inferred_types or {}).get(config.column_index),
        "method": config.method,
        "params": _config_params(config),
        "enabled": config.enabled,
        "created_at": config.created_at,
        "updated_at": config.updated_at,
    }


def run_summary(run: AnomalyRun) -> AnomalyRunSummary:
    return AnomalyRunSummary(
        id=run.id,
        dataset_id=run.dataset_id,
        configs_run=run.configs_run,
        columns_analyzed=run.columns_analyzed,
        records_evaluated=run.records_evaluated,
        anomalies_found=run.anomalies_found,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def result_out(row: AnomalyResult) -> AnomalyResultOut:
    return AnomalyResultOut(
        id=row.id,
        run_id=row.run_id,
        config_id=row.config_id,
        column_index=row.column_index,
        column_name=row.column_name,
        row_index=row.row_index,
        row_number=row.row_index + 1,
        original_value=row.original_value,
        method=row.method,
        observed_value=row.observed_value,
        expected=row.expected,
        explanation=row.explanation,
        detected_at=row.detected_at,
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
