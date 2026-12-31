import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.anomaly import AnomalyConfig, AnomalyResult, AnomalyRun
from app.models.dataset import Dataset
from app.models.validation import ValidationFailure, ValidationRule, ValidationRun
from app.services.dataset_files import TabularData, read_tabular_data
from app.services.errors import (
    DatasetFileError,
    DatasetNotFoundError,
    DatasetServiceError,
    DatasetValidationError,
)
from app.services.quotas import check_upload_quota

logger = logging.getLogger(__name__)
_SUPPORTED_EXTENSIONS = {".csv": "csv", ".xlsx": "xlsx"}


class DatasetService:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.data_directory = Path(self.settings.data_directory)
        self.files_directory = self.data_directory / "files"
        self.tmp_directory = self.data_directory / "tmp"

    def import_dataset(
        self,
        db: Session,
        *,
        temp_path: Path,
        original_filename: str,
        worksheet_name: str | None = None,
        owner_id: str | None = None,
    ) -> Dataset:
        file_format = self._file_format_for(original_filename)
        temp_path = Path(temp_path)
        incoming_bytes = temp_path.stat().st_size if temp_path.exists() else 0
        check_upload_quota(db, self.settings, owner_id, incoming_bytes)

        try:
            tabular = read_tabular_data(
                temp_path,
                file_format,
                worksheet_name=worksheet_name,
                max_data_rows=self.settings.max_dataset_rows,
            )
        except DatasetServiceError:
            raise
        except Exception as exc:
            raise DatasetValidationError(f"Could not import {file_format.upper()} file: {exc}") from exc

        row_count = len(tabular.data)
        column_count = len(tabular.column_names)
        dataset_id = str(uuid4())
        stored_filename = f"{dataset_id}{Path(original_filename).suffix.lower()}"
        destination = self.files_directory / stored_filename
        self._ensure_directories()

        try:
            shutil.move(str(temp_path), str(destination))
        except OSError as exc:
            raise DatasetFileError("Could not store the uploaded dataset file.") from exc

        dataset = Dataset(
            id=dataset_id,
            owner_id=owner_id,
            original_filename=Path(original_filename).name or "dataset",
            stored_filename=stored_filename,
            file_format=file_format,
            worksheet_name=tabular.worksheet_name,
            row_count=row_count,
            column_count=column_count,
            file_size_bytes=destination.stat().st_size,
            encoding=tabular.encoding,
            delimiter=tabular.delimiter,
            column_names=json.dumps(tabular.column_names, ensure_ascii=False),
            uploaded_at=datetime.now(timezone.utc).isoformat(),
        )
        db.add(dataset)
        try:
            db.commit()
            db.refresh(dataset)
        except Exception:
            db.rollback()
            destination.unlink(missing_ok=True)
            raise
        return dataset

    def list_datasets(self, db: Session, owner_id: str | None = None) -> list[Dataset]:
        query = db.query(Dataset)
        if owner_id is not None:
            query = query.filter(Dataset.owner_id == owner_id)
        return query.order_by(Dataset.uploaded_at.desc(), Dataset.id.desc()).all()

    def get_dataset(self, db: Session, dataset_id: str) -> Dataset:
        dataset = db.get(Dataset, dataset_id)
        if dataset is None:
            raise DatasetNotFoundError("Dataset not found.")
        return dataset

    def delete_dataset(self, db: Session, dataset_id: str) -> None:
        dataset = self.get_dataset(db, dataset_id)
        path = self.dataset_path(dataset)
        run_ids = [run.id for run in db.query(ValidationRun.id).filter(ValidationRun.dataset_id == dataset_id)]
        if run_ids:
            db.query(ValidationFailure).filter(ValidationFailure.run_id.in_(run_ids)).delete(synchronize_session=False)
        db.query(ValidationFailure).filter(ValidationFailure.dataset_id == dataset_id).delete(synchronize_session=False)
        db.query(ValidationRun).filter(ValidationRun.dataset_id == dataset_id).delete(synchronize_session=False)
        db.query(ValidationRule).filter(ValidationRule.dataset_id == dataset_id).delete(synchronize_session=False)
        db.query(AnomalyResult).filter(AnomalyResult.dataset_id == dataset_id).delete(synchronize_session=False)
        db.query(AnomalyRun).filter(AnomalyRun.dataset_id == dataset_id).delete(synchronize_session=False)
        db.query(AnomalyConfig).filter(AnomalyConfig.dataset_id == dataset_id).delete(synchronize_session=False)
        db.delete(dataset)
        db.commit()
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Dataset metadata deleted but file could not be removed: %s", path)

    def dataset_path(self, dataset: Dataset) -> Path:
        filename = dataset.stored_filename
        if Path(filename).name != filename or filename in {"", ".", ".."}:
            raise DatasetFileError("Dataset has an invalid stored filename.")
        root = self.files_directory.resolve()
        path = (root / filename).resolve()
        if not path.is_relative_to(root):
            raise DatasetFileError("Dataset file path is outside the data directory.")
        if not path.is_file():
            raise DatasetFileError("Dataset file is missing from local storage.")
        return path

    def load_frame(self, dataset: Dataset) -> tuple[pd.DataFrame, list[str]]:
        path = self.dataset_path(dataset)
        try:
            column_names = json.loads(dataset.column_names)
            tabular: TabularData = read_tabular_data(
                path,
                dataset.file_format,
                worksheet_name=dataset.worksheet_name,
                encoding=dataset.encoding,
                delimiter=dataset.delimiter,
                max_data_rows=None,
            )
        except DatasetServiceError as exc:
            raise DatasetFileError("Stored dataset file could not be read.") from exc
        except Exception as exc:
            raise DatasetFileError("Stored dataset file could not be read.") from exc
        return tabular.data, column_names

    def _file_format_for(self, original_filename: str) -> str:
        extension = Path(original_filename).suffix.lower()
        file_format = _SUPPORTED_EXTENSIONS.get(extension)
        if file_format is None:
            raise DatasetValidationError("Unsupported file type. Upload a .csv or .xlsx file.")
        return file_format

    def _ensure_directories(self) -> None:
        self.files_directory.mkdir(parents=True, exist_ok=True)
        self.tmp_directory.mkdir(parents=True, exist_ok=True)
