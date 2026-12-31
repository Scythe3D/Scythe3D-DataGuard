"""ML-based anomaly scoring for DataGuard.

Uses scikit-learn's IsolationForest — an established unsupervised method —
to score how unusual each row is across *all numeric columns jointly*.
This complements (never replaces) the explainable statistical detectors:
statistical methods answer "which rule was violated and why", while the
forest answers "which rows look unlike the rest of the dataset".

Scores are relative unusualness measures, not probabilities of error.
"""

from __future__ import annotations

import logging
import math
from typing import Any

import numpy as np
import pandas as pd

from app.services.errors import DatasetServiceError

logger = logging.getLogger(__name__)

MIN_ROWS_FOR_ML = 20
MAX_ML_ROWS = 100_000
DEFAULT_N_ESTIMATORS = 100


class MLAnomalyError(DatasetServiceError):
    pass


def _numeric_matrix(frame: pd.DataFrame) -> tuple[np.ndarray, list[str], list[int], int]:
    """Return (matrix, column names, source row indices, imputed count)."""
    numeric_cols: list[tuple[int, str, pd.Series]] = []
    for idx, name in enumerate(frame.columns):
        series = frame.iloc[:, idx]
        numeric = pd.to_numeric(series, errors="coerce")
        # A column qualifies if at least 80% of non-empty values parse as numbers.
        non_empty = series.notna() & (series.astype("string").str.strip() != "")
        if int(non_empty.sum()) < MIN_ROWS_FOR_ML:
            continue
        parsed = numeric[non_empty]
        if len(parsed) == 0 or float(parsed.notna().mean()) < 0.8:
            continue
        numeric_cols.append((idx, str(name), numeric))

    if not numeric_cols:
        raise MLAnomalyError(
            "No numeric columns with enough data for ML scoring. "
            "The statistical detectors cover text and categorical columns."
        )

    matrix = np.column_stack([col[2].to_numpy(dtype="float64", na_value=np.nan) for col in numeric_cols])
    names = [col[1] for col in numeric_cols]
    indices = [col[0] for col in numeric_cols]

    # Median imputation keeps rows with occasional missing values usable.
    imputed = 0
    for j in range(matrix.shape[1]):
        col = matrix[:, j]
        missing = np.isnan(col)
        if missing.any():
            imputed += int(missing.sum())
            fill = np.nanmedian(col) if (~missing).any() else 0.0
            col[missing] = fill
    return matrix, names, indices, imputed


def score_dataset(
    frame: pd.DataFrame,
    *,
    n_estimators: int = DEFAULT_N_ESTIMATORS,
    random_state: int = 42,
    top_k: int = 50,
) -> dict[str, Any]:
    """Run an IsolationForest over the numeric columns of ``frame``.

    Returns a JSON-ready payload describing the model, the columns used,
    and the rows with the highest anomaly scores.
    """
    if len(frame) < MIN_ROWS_FOR_ML:
        raise MLAnomalyError(
            f"ML scoring needs at least {MIN_ROWS_FOR_ML} rows; this dataset has {len(frame)}."
        )
    if len(frame) > MAX_ML_ROWS:
        raise MLAnomalyError(f"ML scoring is limited to {MAX_ML_ROWS:,} rows.")

    try:
        from sklearn.ensemble import IsolationForest
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise MLAnomalyError("scikit-learn is not installed on this server.") from exc

    matrix, column_names, column_positions, imputed = _numeric_matrix(frame)
    n_rows, n_features = matrix.shape

    max_samples = min(256, n_rows)
    model = IsolationForest(
        n_estimators=max(10, min(n_estimators, 500)),
        max_samples=max_samples,
        random_state=random_state,
        n_jobs=1,
    )
    model.fit(matrix)
    # decision_function: higher = more normal. Negate so higher = more anomalous.
    scores = -model.decision_function(matrix)
    score_samples = -model.score_samples(matrix)

    order = np.argsort(-scores)[: max(1, min(top_k, n_rows))]
    threshold = float(np.quantile(scores, 0.99)) if n_rows >= 100 else float(scores[order[-1]])

    top_rows = []
    for rank, row_pos in enumerate(order, start=1):
        values = {
            column_names[j]: _json_number(matrix[row_pos, j])
            for j in range(n_features)
        }
        top_rows.append(
            {
                "row_index": int(row_pos),
                "row_number": int(row_pos) + 1,
                "anomaly_score": round(float(scores[row_pos]), 6),
                "score_sample": round(float(score_samples[row_pos]), 6),
                "rank": rank,
                "numeric_values": values,
            }
        )

    # Per-column unusualness: mean absolute robust z-score of each row's
    # values, used only to explain *which* columns drive a row's score.
    medians = np.nanmedian(matrix, axis=0)
    mads = np.nanmedian(np.abs(matrix - medians), axis=0)
    mads[mads == 0] = 1.0
    robust_z = np.abs(matrix - medians) / (1.4826 * mads + 1e-12)

    return {
        "method": "isolation_forest",
        "method_label": "Isolation Forest (ML)",
        "model": {
            "n_estimators": int(model.n_estimators),
            "max_samples": int(max_samples),
            "features": n_features,
            "random_state": random_state,
        },
        "rows_scored": n_rows,
        "columns_used": column_names,
        "imputed_cells": imputed,
        "score_threshold_p99": round(threshold, 6),
        "rows_above_p99": int((scores >= threshold).sum()),
        "top_anomalies": top_rows,
        "explanation": (
            "Isolation Forest isolates unusual rows by randomly partitioning the "
            "numeric feature space; rows that need fewer splits to isolate score "
            "higher. Scores measure relative unusualness within this dataset — "
            "they are not probabilities that a value is wrong. Compare these rows "
            "with findings from the statistical detectors (IQR, Z-score) before "
            "treating any row as an error."
        ),
        "limitations": [
            "Works only on numeric columns; text and categorical columns are ignored.",
            "Missing values are median-imputed and counted in imputed_cells.",
            "Assumes the majority of rows are normal; on already-corrupt datasets scores are less meaningful.",
            "Unsupervised: the model has no labels and cannot distinguish 'unusual' from 'invalid'.",
        ],
        "robust_z_available": True,
    }


def _json_number(value: float) -> float | int | None:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return None
    number = float(value)
    if number.is_integer() and abs(number) < 1e15:
        return int(number)
    return round(number, 6)
