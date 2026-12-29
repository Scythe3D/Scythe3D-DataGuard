"""Statistical anomaly detection methods.

Each method is a pure function over a column's non-missing text values.
Methods declare which inferred column types they apply to and validate
their own parameters. Every result carries an explanation; methods that
cannot produce reliable output (too few observations, zero variance,
zero MAD, high-cardinality noise) report a skip note instead of guessing.
"""

import math
import re
import statistics
from collections import Counter
from datetime import datetime

import pandas as pd

from app.services.errors import RuleConfigError
from app.services.profiling import _DATE_PATTERN

NUMERIC_TYPES = {"integer", "float"}
DATE_TYPES = {"date", "datetime"}
FREQUENCY_TYPES = {"text", "categorical", "boolean", "mixed", "unknown", "empty", "date", "datetime"}

MIN_NUMERIC_OBSERVATIONS = 5
MIN_Z_OBSERVATIONS = 3
MIN_MODIFIED_Z_OBSERVATIONS = 5
DEFAULT_FREQUENCY_MIN_ROWS = 20
MIN_FREQUENCY_ROWS = 5

METHOD_SPECS: dict[str, dict] = {
    "iqr": {
        "label": "IQR outlier",
        "description": "Flags numeric values outside Q1 − k·IQR and Q3 + k·IQR.",
        "limitation": "Assumes an roughly symmetric, unimodal distribution; skewed data can produce many flags. Needs at least 5 numeric values and a non-zero IQR.",
        "applicable_types": NUMERIC_TYPES,
        "params": [
            {"name": "multiplier", "label": "IQR multiplier", "kind": "number", "default": 1.5, "minimum": 0.1, "maximum": 10.0},
        ],
    },
    "zscore": {
        "label": "Z-score",
        "description": "Flags values whose standard score exceeds a threshold from the mean.",
        "limitation": "Sensitive to outliers themselves and assumes approximate normality; prefer modified Z-score for skewed data. Needs variance > 0.",
        "applicable_types": NUMERIC_TYPES,
        "params": [
            {"name": "threshold", "label": "Z threshold", "kind": "number", "default": 3.0, "minimum": 0.5, "maximum": 20.0},
        ],
    },
    "modified_zscore": {
        "label": "Modified Z-score",
        "description": "Flags values far from the median measured in median absolute deviations.",
        "limitation": "Robust to outliers but less familiar; needs a non-zero MAD, so constant columns are skipped.",
        "applicable_types": NUMERIC_TYPES,
        "params": [
            {"name": "threshold", "label": "Modified Z threshold", "kind": "number", "default": 3.5, "minimum": 0.5, "maximum": 20.0},
        ],
    },
    "frequency": {
        "label": "Rare category",
        "description": "Flags categorical values that occur very few times and occupy a tiny share of the column.",
        "limitation": "On high-cardinality columns most values are rare by nature; results are statistical unusualness, not errors. Skipped when the dataset is too small to be evidence.",
        "applicable_types": FREQUENCY_TYPES,
        "params": [
            {"name": "max_count", "label": "Max occurrences", "kind": "integer", "default": 2, "minimum": 1, "maximum": 1000},
            {"name": "max_percentage", "label": "Max share %", "kind": "number", "default": 1.0, "minimum": 0.0, "maximum": 100.0},
            {"name": "min_rows", "label": "Min rows for evidence", "kind": "integer", "default": DEFAULT_FREQUENCY_MIN_ROWS, "minimum": MIN_FREQUENCY_ROWS, "maximum": 1_000_000},
        ],
    },
    "date_anomaly": {
        "label": "Date anomaly",
        "description": "Flags dates outside configured bounds or unusually distant from the dataset's date distribution.",
        "limitation": "An old or future date is not automatically wrong — only configured bounds or statistical distance flag it. Unparseable dates are skipped (use a date type validation rule for those).",
        "applicable_types": DATE_TYPES,
        "params": [
            {"name": "min_date", "label": "Earliest expected", "kind": "date", "default": None},
            {"name": "max_date", "label": "Latest expected", "kind": "date", "default": None},
            {"name": "max_distance_days", "label": "Max days from median", "kind": "integer", "default": None, "minimum": 1, "maximum": 36500},
        ],
    },
}


def method_names() -> list[str]:
    return list(METHOD_SPECS)


def method_descriptor(method: str) -> dict | None:
    spec = METHOD_SPECS.get(method)
    if spec is None:
        return None
    return {
        "method": method,
        "label": spec["label"],
        "description": spec["description"],
        "limitation": spec["limitation"],
        "applicable_types": sorted(spec["applicable_types"]),
        "params": [dict(param) for param in spec["params"]],
    }


def compatible_methods(inferred_type: str) -> list[str]:
    return [name for name, spec in METHOD_SPECS.items() if inferred_type in spec["applicable_types"]]


def validate_method_params(method: str, params: object) -> dict:
    spec = METHOD_SPECS.get(method)
    if spec is None:
        raise RuleConfigError(f"Unknown detection method '{method}'.")
    if not isinstance(params, dict):
        raise RuleConfigError("Detection parameters must be an object.")

    allowed = {param["name"] for param in spec["params"]}
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise RuleConfigError(f"Unsupported parameters for '{method}': {', '.join(unknown)}.")

    normalized: dict = {}
    for param in spec["params"]:
        name = param["name"]
        value = params.get(name, param.get("default"))
        normalized[name] = _coerce_param(param, value, method)
    return normalized


def _coerce_param(param: dict, value: object, method: str) -> object:
    name = param["name"]
    kind = param["kind"]
    if value is None:
        if param.get("default") is not None or name in {"min_date", "max_date", "max_distance_days"}:
            return None
        raise RuleConfigError(f"Parameter '{name}' for '{method}' is required.")
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RuleConfigError(f"Parameter '{name}' must be a number.")
        result = float(value)
        if not math.isfinite(result):
            raise RuleConfigError(f"Parameter '{name}' must be finite.")
    elif kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise RuleConfigError(f"Parameter '{name}' must be an integer.")
        result = value
    elif kind == "date":
        if not isinstance(value, str) or not value.strip():
            raise RuleConfigError(f"Parameter '{name}' must be an ISO date string.")
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise RuleConfigError(f"Parameter '{name}' is not a valid ISO date: {value}") from exc
        return parsed.date().isoformat()
    else:
        result = value

    minimum = param.get("minimum")
    maximum = param.get("maximum")
    if minimum is not None and result < minimum:
        raise RuleConfigError(f"Parameter '{name}' must be at least {minimum}.")
    if maximum is not None and result > maximum:
        raise RuleConfigError(f"Parameter '{name}' must be at most {maximum}.")
    return result


def evaluate_method(method: str, params: dict, entries: list[tuple[int, str]]) -> tuple[list[dict], str | None]:
    """Evaluate one method over (row_index, text) pairs.

    Returns (anomalies, skip_note). An empty anomalies list with a note
    means the method could not run reliably on this data.
    """
    evaluator = _EVALUATORS.get(method)
    if evaluator is None:
        return [], f"Unknown detection method '{method}'."
    return evaluator(params, entries)


def _anomaly(row_index: int, value: str, observed: str, expected: str, explanation: str) -> dict:
    return {
        "row_index": row_index,
        "original_value": value[:500],
        "observed_value": observed[:255],
        "expected": expected[:255],
        "explanation": explanation[:500],
    }


def _numeric_entries(entries: list[tuple[int, str]]) -> tuple[list[tuple[int, float, str]], int]:
    parsed: list[tuple[int, float, str]] = []
    skipped = 0
    for row_index, text in entries:
        try:
            number = float(text.strip())
        except (ValueError, AttributeError):
            skipped += 1
            continue
        if math.isfinite(number):
            parsed.append((row_index, number, text))
        else:
            skipped += 1
    return parsed, skipped


def _eval_iqr(params: dict, entries: list[tuple[int, str]]) -> tuple[list[dict], str | None]:
    parsed, skipped = _numeric_entries(entries)
    n = len(parsed)
    if n < MIN_NUMERIC_OBSERVATIONS:
        return [], f"Skipped: only {n} numeric observations (need at least {MIN_NUMERIC_OBSERVATIONS})."
    values = sorted(number for _, number, _ in parsed)
    q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
    iqr = q3 - q1
    if iqr == 0:
        return [], "Skipped: constant column (IQR is zero)."
    multiplier = float(params.get("multiplier", 1.5))
    lower = q1 - multiplier * iqr
    upper = q3 + multiplier * iqr
    anomalies = []
    for row_index, number, text in parsed:
        if number < lower:
            anomalies.append(_anomaly(row_index, text, f"{number:.6g}", f"[{lower:.6g}, {upper:.6g}]",
                                      f"Value is below the lower IQR boundary ({lower:.6g})."))
        elif number > upper:
            anomalies.append(_anomaly(row_index, text, f"{number:.6g}", f"[{lower:.6g}, {upper:.6g}]",
                                      f"Value exceeds the upper IQR boundary ({upper:.6g})."))
    if skipped:
        return anomalies, f"{skipped} non-numeric value(s) skipped."
    return anomalies, None


def _eval_zscore(params: dict, entries: list[tuple[int, str]]) -> tuple[list[dict], str | None]:
    parsed, skipped = _numeric_entries(entries)
    n = len(parsed)
    if n < MIN_Z_OBSERVATIONS:
        return [], f"Skipped: only {n} numeric observations (need at least {MIN_Z_OBSERVATIONS})."
    values = [number for _, number, _ in parsed]
    mean = statistics.fmean(values)
    stdev = statistics.stdev(values)
    if stdev == 0:
        return [], "Skipped: zero variance in column."
    threshold = float(params.get("threshold", 3.0))
    anomalies = []
    for row_index, number, text in parsed:
        z = (number - mean) / stdev
        if abs(z) > threshold:
            direction = "above" if z > 0 else "below"
            anomalies.append(_anomaly(row_index, text, f"{z:.2f}", f"|z| ≤ {threshold:g}",
                                      f"Value is {abs(z):.1f} standard deviations {direction} the mean (threshold {threshold:g})."))
    if skipped:
        return anomalies, f"{skipped} non-numeric value(s) skipped."
    return anomalies, None


def _eval_modified_zscore(params: dict, entries: list[tuple[int, str]]) -> tuple[list[dict], str | None]:
    parsed, skipped = _numeric_entries(entries)
    n = len(parsed)
    if n < MIN_MODIFIED_Z_OBSERVATIONS:
        return [], f"Skipped: only {n} numeric observations (need at least {MIN_MODIFIED_Z_OBSERVATIONS})."
    median = statistics.median(number for _, number, _ in parsed)
    deviations = [abs(number - median) for _, number, _ in parsed]
    mad = statistics.median(deviations)
    if mad == 0:
        return [], "Skipped: zero median absolute deviation."
    threshold = float(params.get("threshold", 3.5))
    anomalies = []
    for row_index, number, text in parsed:
        mz = 0.6745 * (number - median) / mad
        if abs(mz) > threshold:
            direction = "above" if mz > 0 else "below"
            anomalies.append(_anomaly(row_index, text, f"{mz:.2f}", f"|modified z| ≤ {threshold:g}",
                                      f"Value is {abs(mz):.1f} MAD units {direction} the median (threshold {threshold:g})."))
    if skipped:
        return anomalies, f"{skipped} non-numeric value(s) skipped."
    return anomalies, None


def _eval_frequency(params: dict, entries: list[tuple[int, str]]) -> tuple[list[dict], str | None]:
    total = len(entries)
    min_rows = int(params.get("min_rows", DEFAULT_FREQUENCY_MIN_ROWS))
    if total < min_rows:
        return [], f"Skipped: {total} records is below the {min_rows}-row evidence threshold."
    counts = Counter(text.strip() for _, text in entries)
    max_count = int(params.get("max_count", 2))
    max_percentage = float(params.get("max_percentage", 1.0))
    anomalies = []
    for row_index, text in entries:
        value = text.strip()
        count = counts[value]
        percentage = count / total * 100
        if count <= max_count and percentage <= max_percentage:
            anomalies.append(_anomaly(
                row_index, text, f"{count} ({percentage:.2f}%)",
                f"count > {max_count} or share > {max_percentage:g}%",
                f"This category appears in only {count} record(s) ({percentage:.2f}% of the column).",
            ))
    return anomalies, None


def _eval_date_anomaly(params: dict, entries: list[tuple[int, str]]) -> tuple[list[dict], str | None]:
    min_date = _parse_param_date(params.get("min_date"))
    max_date = _parse_param_date(params.get("max_date"))
    max_distance = params.get("max_distance_days")
    distance_threshold = int(max_distance) if max_distance is not None else None

    parsed: list[tuple[int, datetime, str]] = []
    invalid = 0
    for row_index, text in entries:
        instant = _parse_instant(text.strip())
        if instant is None:
            invalid += 1
            continue
        parsed.append((row_index, instant, text))

    anomalies: list[dict] = []
    bounds_expected = ""
    if min_date is not None or max_date is not None:
        bounds_expected = f"[{min_date.isoformat() if min_date else '…'}, {max_date.isoformat() if max_date else '…'}]"
        for row_index, instant, text in parsed:
            day = instant.date()
            if min_date is not None and day < min_date:
                anomalies.append(_anomaly(row_index, text, day.isoformat(), bounds_expected,
                                          f"Date is before the configured earliest bound ({min_date.isoformat()})."))
            elif max_date is not None and day > max_date:
                anomalies.append(_anomaly(row_index, text, day.isoformat(), bounds_expected,
                                          f"Date is after the configured latest bound ({max_date.isoformat()})."))

    distances: list[float] | None = None
    median_day = None
    mad_days = None
    if len(parsed) >= 10:
        timestamps = sorted(instant.timestamp() for _, instant, _ in parsed)
        median_ts = timestamps[len(timestamps) // 2] if len(timestamps) % 2 else (timestamps[len(timestamps) // 2 - 1] + timestamps[len(timestamps) // 2]) / 2
        median_day = datetime.fromtimestamp(median_ts).date()
        deviations = sorted(abs((instant.date() - median_day).days) for _, instant, _ in parsed)
        mad_days = deviations[len(deviations) // 2] if len(deviations) % 2 else (deviations[len(deviations) // 2 - 1] + deviations[len(deviations) // 2]) / 2
        if distance_threshold is None and mad_days and mad_days > 0:
            distance_threshold = max(1, round(3 * mad_days))
        if distance_threshold is not None:
            flagged_rows = {item["row_index"] for item in anomalies}
            for row_index, instant, text in parsed:
                if row_index in flagged_rows:
                    continue
                distance = abs((instant.date() - median_day).days)
                if distance > distance_threshold:
                    anomalies.append(_anomaly(
                        row_index, text, f"{distance} days",
                        f"within {distance_threshold} days of median {median_day.isoformat()}",
                        f"Date is {distance} days from the dataset median, beyond the {distance_threshold}-day threshold.",
                    ))
            distances = deviations

    note = None
    notes = []
    if invalid:
        notes.append(f"{invalid} unparseable date value(s) skipped.")
    if not parsed:
        notes.append("Skipped: no parseable dates in column.")
    if len(parsed) < 10 and distance_threshold is None and min_date is None and max_date is None:
        notes.append("Skipped: fewer than 10 dates and no bounds configured; distance detection needs more data.")
    if notes:
        note = " ".join(notes)
    return anomalies, note


_EVALUATORS = {
    "iqr": _eval_iqr,
    "zscore": _eval_zscore,
    "modified_zscore": _eval_modified_zscore,
    "frequency": _eval_frequency,
    "date_anomaly": _eval_date_anomaly,
}


def _parse_instant(value: str) -> datetime | None:
    if not value or not re.match(_DATE_PATTERN, value):
        return None
    try:
        # Fast path for ISO-style values; avoids a pandas call per cell.
        return datetime.fromisoformat(value)
    except ValueError:
        pass
    try:
        parsed = pd.to_datetime(value, errors="coerce")
    except (TypeError, ValueError):
        return None
    if pd.isna(parsed):
        return None
    return parsed.to_pydatetime()


def _parse_param_date(value: object):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00")).date()
    except ValueError:
        return None
