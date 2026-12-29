import math
import re
from collections import Counter
from datetime import date, datetime

import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.dataset import Dataset
from app.schemas.datasets import (
    ColumnProfile,
    DatasetOverview,
    DatasetProfile,
    DateStats,
    NumericStats,
    TextStats,
    TopValue,
    TypeDistribution,
)
from app.services.datasets import DatasetService
from app.services.errors import DatasetNotFoundError
from app.services.serializers import dataset_summary

_NUMERIC_PATTERN = r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$"
_INTEGER_PATTERN = r"^[+-]?\d+$"
_DATE_PATTERN = (
    r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})"
    r"(?:[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)
_TIME_PATTERN = r"[T ]\d{1,2}:\d{2}"
_BOOLEAN_VALUES = {"true", "false", "yes", "no", "y", "n"}
_TEXT_TYPES = {"text", "mixed", "boolean"}
_DATE_TYPES = {"date", "datetime"}


class DatasetProfiler:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.datasets = DatasetService(self.settings)

    def profile(self, db: Session, dataset_id: str) -> DatasetProfile:
        dataset = self.datasets.get_dataset(db, dataset_id)
        frame, column_names = self.datasets.load_frame(dataset)
        return build_dataset_profile(
            dataset,
            frame,
            column_names,
            top_values_limit=self.settings.profile_top_values,
        )

    def column_profile(self, db: Session, dataset_id: str, column_index: int) -> ColumnProfile:
        dataset = self.datasets.get_dataset(db, dataset_id)
        frame, column_names = self.datasets.load_frame(dataset)
        if column_index < 0 or column_index >= frame.shape[1]:
            raise DatasetNotFoundError("Column not found.")
        return build_column_profile(
            frame,
            column_names,
            column_index,
            top_values_limit=self.settings.profile_top_values,
        )


def build_dataset_profile(
    dataset: Dataset,
    frame: pd.DataFrame,
    column_names: list[str],
    *,
    top_values_limit: int = 10,
) -> DatasetProfile:
    columns = [
        build_column_profile(frame, column_names, index, top_values_limit=top_values_limit)
        for index in range(frame.shape[1])
    ]
    type_counts = Counter(column.inferred_type for column in columns)
    total_cells = int(len(frame) * frame.shape[1])
    missing_cells = sum(column.missing_count for column in columns)
    completeness = 100.0 if total_cells == 0 else max(0.0, min(100.0, 100 * (1 - missing_cells / total_cells)))

    overview = DatasetOverview(
        row_count=int(len(frame)),
        column_count=int(frame.shape[1]),
        memory_usage_bytes=int(frame.memory_usage(index=True, deep=True).sum()),
        duplicate_row_count=int(frame.duplicated().sum()),
        missing_cell_count=int(missing_cells),
        completeness_percentage=completeness,
        type_distribution=[
            TypeDistribution(inferred_type=type_name, count=count)
            for type_name, count in sorted(type_counts.items())
        ],
    )
    return DatasetProfile(dataset=dataset_summary(dataset), overview=overview, columns=columns)


def build_column_profile(
    frame: pd.DataFrame,
    column_names: list[str],
    column_index: int,
    *,
    top_values_limit: int = 10,
) -> ColumnProfile:
    series = frame.iloc[:, column_index]
    row_count = len(series)
    name = column_names[column_index] if column_index < len(column_names) else f"Column {column_index + 1}"
    texts = series.map(_to_text)
    stripped = texts.str.strip()

    empty_value_count = int(texts.eq("").sum())
    whitespace_only_count = int((texts.notna() & texts.ne("") & stripped.eq("")).sum())
    missing_mask = stripped.isna() | stripped.eq("")
    meaningful_mask = ~missing_mask
    meaningful_texts = stripped[meaningful_mask]

    non_null_count = int(meaningful_mask.sum())
    missing_count = int(missing_mask.sum())
    unique_count = int(meaningful_texts.nunique())
    duplicate_value_count = max(0, non_null_count - unique_count)

    type_counts = _type_counts(meaningful_texts)
    inferred_type = _infer_type(type_counts, non_null_count, meaningful_texts)

    numeric_stats = None
    text_stats = None
    date_stats = None

    if inferred_type in {"integer", "float"}:
        numeric_stats = _numeric_stats(meaningful_texts)
    if inferred_type in _TEXT_TYPES:
        text_stats = _text_stats(meaningful_texts, unique_count, top_values_limit)
    if inferred_type in _DATE_TYPES:
        date_stats = _date_stats(meaningful_texts, non_null_count)

    return ColumnProfile(
        column_index=column_index,
        name=name,
        inferred_type=inferred_type,
        non_null_count=non_null_count,
        missing_count=missing_count,
        missing_percentage=(missing_count / row_count * 100) if row_count else 0.0,
        unique_count=unique_count,
        duplicate_value_count=duplicate_value_count,
        empty_value_count=empty_value_count,
        whitespace_only_count=whitespace_only_count,
        numeric_stats=numeric_stats,
        text_stats=text_stats,
        date_stats=date_stats,
    )


def _type_counts(texts: pd.Series) -> Counter:
    if texts.empty:
        return Counter({"text": 0})

    numeric_mask = texts.str.fullmatch(_NUMERIC_PATTERN, na=False)
    boolean_mask = texts.str.lower().isin(_BOOLEAN_VALUES)
    date_candidate_mask = texts.str.contains(_DATE_PATTERN, na=False, regex=True)
    date_mask = pd.Series(False, index=texts.index)

    if date_candidate_mask.any():
        try:
            parsed = pd.to_datetime(
                texts.where(date_candidate_mask),
                errors="coerce",
                format="mixed",
            )
            date_mask = date_candidate_mask & parsed.notna()
        except (TypeError, ValueError):
            date_mask = pd.Series(False, index=texts.index)

    text_mask = ~(numeric_mask | boolean_mask | date_mask)
    return Counter(
        {
            "number": int(numeric_mask.sum()),
            "boolean": int(boolean_mask.sum()),
            "date": int(date_mask.sum()),
            "text": int(text_mask.sum()),
        }
    )


def _infer_type(type_counts: Counter, non_null_count: int, texts: pd.Series) -> str:
    if non_null_count == 0:
        return "empty"
    if type_counts["number"] == non_null_count:
        if texts.str.fullmatch(_INTEGER_PATTERN, na=False).all():
            return "integer"
        return "float"
    if type_counts["boolean"] == non_null_count:
        return "boolean"
    if type_counts["date"] / non_null_count >= 0.8 and type_counts["date"] > 0:
        return "datetime" if _contains_time(texts, type_counts) else "date"
    if type_counts["text"] == non_null_count or type_counts["text"] / non_null_count >= 0.8:
        return "text"
    return "mixed"


def _contains_time(texts: pd.Series, type_counts: Counter) -> bool:
    if type_counts["date"] == 0:
        return False
    date_like = texts[texts.str.contains(_DATE_PATTERN, na=False, regex=True)]
    if date_like.empty:
        return False
    try:
        parsed = pd.to_datetime(date_like, errors="coerce", format="mixed")
    except (TypeError, ValueError):
        return False
    valid_texts = date_like[parsed.notna()]
    return bool(valid_texts.str.contains(_TIME_PATTERN, na=False, regex=True).any())


def _numeric_stats(texts: pd.Series) -> NumericStats:
    values = pd.to_numeric(texts, errors="coerce").dropna()
    if values.empty:
        return NumericStats()
    q1, q2, q3 = [float(value) for value in values.quantile([0.25, 0.5, 0.75])]
    return NumericStats(
        minimum=_finite_float(values.min()),
        maximum=_finite_float(values.max()),
        mean=_finite_float(values.mean()),
        median=_finite_float(values.median()),
        stddev=_finite_float(values.std(ddof=1)),
        q1=_finite_float(q1),
        q2=_finite_float(q2),
        q3=_finite_float(q3),
    )


def _text_stats(texts: pd.Series, unique_count: int, top_values_limit: int) -> TextStats:
    counts = texts.value_counts().head(top_values_limit)
    total = len(texts)
    return TextStats(
        top_values=[
            TopValue(value=str(value), count=int(count), percentage=(count / total * 100) if total else 0.0)
            for value, count in counts.items()
        ],
        distinct_count=unique_count,
    )


def _date_stats(texts: pd.Series, non_null_count: int) -> DateStats:
    date_like = texts.str.contains(_DATE_PATTERN, na=False, regex=True)
    parsed = pd.to_datetime(texts[date_like], errors="coerce", format="mixed")
    valid_dates = parsed.dropna()
    if valid_dates.empty:
        return DateStats(earliest=None, latest=None, invalid_date_count=non_null_count)
    return DateStats(
        earliest=valid_dates.min().isoformat(),
        latest=valid_dates.max().isoformat(),
        invalid_date_count=max(0, non_null_count - int(valid_dates.size)),
    )


def _to_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple, dict, set)) and pd.isna(value):
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return value.isoformat()
    return str(value)


def _finite_float(value: object) -> float | None:
    try:
        result = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None
