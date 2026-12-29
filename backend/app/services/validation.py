import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.validation import ValidationFailure, ValidationRule, ValidationRun
from app.schemas.validation import FailureOut, RuleResult, RunDetail, RunSummary
from app.services.datasets import DatasetService
from app.services.errors import ValidationRunNotFoundError
from app.services.profiling import (
    _BOOLEAN_VALUES,
    _DATE_PATTERN,
    _INTEGER_PATTERN,
    _NUMERIC_PATTERN,
    _to_text,
)
from app.services.regex_safety import RegexSafetyError, compile_safe_pattern
from app.services.rules import column_names_for, rule_config

_FAILURE_VALUE_LIMIT = 500
_REASON_VALUE_LIMIT = 80
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ValidationEngine:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.datasets = DatasetService(self.settings)

    def run(self, db: Session, dataset_id: str) -> ValidationRun:
        dataset = self.datasets.get_dataset(db, dataset_id)
        all_rules = (
            db.query(ValidationRule)
            .filter(ValidationRule.dataset_id == dataset_id)
            .order_by(ValidationRule.created_at.asc(), ValidationRule.id.asc())
            .all()
        )
        rules = [rule for rule in all_rules if rule.enabled]
        started_at = _utc_now()
        run = ValidationRun(
            id=str(uuid4()),
            dataset_id=dataset_id,
            rules_total=len(all_rules),
            started_at=started_at,
            finished_at=started_at,
        )
        db.add(run)

        if rules:
            frame, column_names = self.datasets.load_frame(dataset)
        else:
            frame, column_names = pd.DataFrame(), []

        results: list[dict] = []
        total_failures = 0
        cell_evaluations = 0
        for rule in rules:
            result, failures = evaluate_rule(rule, frame, column_names, run.id, dataset_id)
            results.append(result)
            total_failures += len(failures)
            cell_evaluations += result["records_evaluated"]
            for failure in failures:
                db.add(ValidationFailure(**failure))

        rules_failed = sum(1 for item in results if item["failing_records"] > 0)
        run.rules_evaluated = len(results)
        run.rules_passed = len(results) - rules_failed
        run.rules_failed = rules_failed
        run.records_evaluated = int(len(frame))
        run.cell_evaluations = cell_evaluations
        run.total_failures = total_failures
        run.pass_percentage = _pass_percentage(cell_evaluations, total_failures)
        run.results = json.dumps(results, ensure_ascii=False)
        run.finished_at = _utc_now()
        db.commit()
        db.refresh(run)
        return run

    def list_runs(self, db: Session, dataset_id: str) -> list[ValidationRun]:
        self.datasets.get_dataset(db, dataset_id)
        return (
            db.query(ValidationRun)
            .filter(ValidationRun.dataset_id == dataset_id)
            .order_by(ValidationRun.started_at.desc(), ValidationRun.id.desc())
            .all()
        )

    def get_run(self, db: Session, dataset_id: str, run_id: str) -> ValidationRun:
        self.datasets.get_dataset(db, dataset_id)
        run = db.get(ValidationRun, run_id)
        if run is None or run.dataset_id != dataset_id:
            raise ValidationRunNotFoundError("Validation run not found.")
        return run

    def latest_run(self, db: Session, dataset_id: str) -> ValidationRun:
        self.datasets.get_dataset(db, dataset_id)
        run = (
            db.query(ValidationRun)
            .filter(ValidationRun.dataset_id == dataset_id)
            .order_by(ValidationRun.started_at.desc(), ValidationRun.id.desc())
            .first()
        )
        if run is None:
            raise ValidationRunNotFoundError("No validation runs exist for this dataset.")
        return run

    def failures_query(
        self,
        db: Session,
        run: ValidationRun,
        *,
        column_index: int | None = None,
        rule_id: str | None = None,
        failure_kind: str | None = None,
        search: str | None = None,
    ):
        query = db.query(ValidationFailure).filter(ValidationFailure.run_id == run.id)
        if column_index is not None:
            query = query.filter(ValidationFailure.column_index == column_index)
        if rule_id:
            query = query.filter(ValidationFailure.rule_id == rule_id)
        if failure_kind:
            query = query.filter(ValidationFailure.failure_kind == failure_kind)
        if search:
            like = f"%{search}%"
            query = query.filter(
                (ValidationFailure.original_value.like(like))
                | (ValidationFailure.failure_reason.like(like))
                | (ValidationFailure.column_name.like(like))
                | (ValidationFailure.rule_name.like(like))
            )
        return query.order_by(ValidationFailure.row_index.asc(), ValidationFailure.id.asc())

    def run_detail(
        self,
        db: Session,
        dataset_id: str,
        run_id: str,
        *,
        column_index: int | None = None,
        rule_id: str | None = None,
        failure_kind: str | None = None,
        search: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> RunDetail:
        run = self.get_run(db, dataset_id, run_id)
        failures_query = self.failures_query(
            db, run, column_index=column_index, rule_id=rule_id, failure_kind=failure_kind, search=search
        )
        total = failures_query.count()
        rows = failures_query.offset(offset).limit(limit).all()
        return RunDetail(
            run=run_summary(run),
            results=[RuleResult(**item) for item in json.loads(run.results or "[]")],
            failures=[failure_out(row) for row in rows],
            failures_total=total,
            failures_returned=len(rows),
        )

    def export_rows(self, db: Session, dataset_id: str, run_id: str) -> list[ValidationFailure]:
        run = self.get_run(db, dataset_id, run_id)
        return (
            db.query(ValidationFailure)
            .filter(ValidationFailure.run_id == run.id)
            .order_by(ValidationFailure.row_index.asc(), ValidationFailure.id.asc())
            .all()
        )


def evaluate_rule(
    rule: ValidationRule,
    frame: pd.DataFrame,
    column_names: list[str],
    run_id: str,
    dataset_id: str,
) -> tuple[dict, list[dict]]:
    column_index = rule.column_index
    column_name = column_names[column_index] if 0 <= column_index < len(column_names) else f"Column {column_index + 1}"
    config = rule_config(rule)
    if rule.rule_type == "pattern" and isinstance(config.get("pattern"), str):
        try:
            config["_compiled"] = compile_safe_pattern(config["pattern"])
        except RegexSafetyError:
            config["_unsafe"] = True
    texts: list[str | None] = []
    if 0 <= column_index < frame.shape[1]:
        texts = frame.iloc[:, column_index].map(_to_text).tolist()
    else:
        texts = [None] * len(frame)

    evaluator = _EVALUATORS.get(rule.rule_type)
    if evaluator is None:
        evaluator = lambda _text, _config: (True, "")

    missing = [_is_missing(text) for text in texts]
    duplicate_counts: Counter[str] = Counter()
    if rule.rule_type == "unique":
        duplicate_counts = Counter(text.strip() for text, is_missing in zip(texts, missing) if not is_missing and text is not None)

    evaluated = 0
    failures: list[dict] = []
    for row_index, (text, is_missing_value) in enumerate(zip(texts, missing)):
        if rule.rule_type != "required" and is_missing_value:
            continue
        evaluated += 1
        passed, kind, reason = evaluator(text, config, duplicate_counts, is_missing_value)
        if passed:
            continue
        display = "" if text is None else text
        failures.append(
            {
                "run_id": run_id,
                "dataset_id": dataset_id,
                "rule_id": rule.id,
                "rule_name": rule.name,
                "column_index": column_index,
                "column_name": column_name,
                "row_index": row_index,
                "original_value": display[:_FAILURE_VALUE_LIMIT],
                "failure_kind": kind,
                "failure_reason": reason[:500],
            }
        )

    failing = len(failures)
    result = {
        "rule_id": rule.id,
        "rule_name": rule.name,
        "rule_type": rule.rule_type,
        "column_index": column_index,
        "column_name": column_name,
        "records_evaluated": evaluated,
        "passing_records": evaluated - failing,
        "failing_records": failing,
        "pass_percentage": _pass_percentage(evaluated, failing),
    }
    return result, failures


def _is_missing(text: str | None) -> bool:
    return text is None or text.strip() == ""


def _pass_percentage(evaluated: int, failures: int) -> float:
    if evaluated <= 0:
        return 100.0
    return max(0.0, min(100.0, 100.0 * (evaluated - failures) / evaluated))


def _clip(value: str | None) -> str:
    text = "" if value is None else value
    if len(text) > _REASON_VALUE_LIMIT:
        return text[: _REASON_VALUE_LIMIT - 1] + "…"
    return text


def _eval_required(text: str | None, config: dict, duplicates: Counter, missing: bool):
    if missing:
        return False, "missing", "Missing required value."
    return True, "", ""


def _eval_unique(text: str | None, config: dict, duplicates: Counter, missing: bool):
    if missing:
        return True, "", ""
    count = duplicates.get((text or "").strip(), 0)
    if count > 1:
        return False, "duplicate", f"Duplicate value '{_clip(text)}' appears {count} times in this column."
    return True, "", ""


def _eval_type(text: str | None, config: dict, duplicates: Counter, missing: bool):
    expected = config.get("expected_type")
    value = (text or "").strip()
    checks = {
        "integer": lambda v: bool(re.fullmatch(_INTEGER_PATTERN, v)),
        "number": lambda v: bool(re.fullmatch(_NUMERIC_PATTERN, v)),
        "boolean": lambda v: v.lower() in _BOOLEAN_VALUES,
        "date": lambda v: _parse_instant(v) is not None,
        "text": lambda v: not (
            re.fullmatch(_INTEGER_PATTERN, v)
            or re.fullmatch(_NUMERIC_PATTERN, v)
            or v.lower() in _BOOLEAN_VALUES
            or _parse_instant(v) is not None
        ),
    }
    check = checks.get(expected)
    if check is None or check(value):
        return True, "", ""
    return False, "invalid", f"Value '{_clip(text)}' is not a valid {expected}."


def _eval_numeric_range(text: str | None, config: dict, duplicates: Counter, missing: bool):
    try:
        value = float((text or "").strip())
    except ValueError:
        return False, "invalid", f"Value '{_clip(text)}' is not a number."
    if not math.isfinite(value):
        return False, "invalid", f"Value '{_clip(text)}' is not a finite number."
    minimum = config.get("min")
    maximum = config.get("max")
    if minimum is not None and value < minimum:
        return False, "invalid", f"Value {value:g} is below the minimum of {minimum:g}."
    if maximum is not None and value > maximum:
        return False, "invalid", f"Value {value:g} is above the maximum of {maximum:g}."
    return True, "", ""


def _eval_length(text: str | None, config: dict, duplicates: Counter, missing: bool):
    length = len(text or "")
    minimum = config.get("min")
    maximum = config.get("max")
    if minimum is not None and length < minimum:
        return False, "invalid", f"Length {length} is below the minimum of {minimum}."
    if maximum is not None and length > maximum:
        return False, "invalid", f"Length {length} is above the maximum of {maximum}."
    return True, "", ""


def _eval_allowed_values(text: str | None, config: dict, duplicates: Counter, missing: bool):
    allowed = set(config.get("values") or [])
    if (text or "").strip() in allowed:
        return True, "", ""
    return False, "invalid", f"Value '{_clip(text)}' is not in the allowed values list."


def _eval_pattern(text: str | None, config: dict, duplicates: Counter, missing: bool):
    if config.get("_unsafe"):
        return False, "invalid", "Rule pattern was rejected by the regex safety policy."
    compiled = config.get("_compiled")
    if compiled is None:
        pattern = config.get("pattern") or ""
        try:
            compiled = compile_safe_pattern(pattern)
        except RegexSafetyError as exc:
            return False, "invalid", f"Rule pattern is not allowed: {exc}"
    if compiled.search(text or ""):
        return True, "", ""
    return False, "invalid", f"Value '{_clip(text)}' does not match pattern '{_clip(config.get('pattern') or '')}'."


def _eval_date_range(text: str | None, config: dict, duplicates: Counter, missing: bool):
    instant = _parse_instant((text or "").strip())
    if instant is None:
        return False, "invalid", f"Value '{_clip(text)}' is not a valid date."
    minimum = _parse_bound(config.get("min_date"))
    maximum = _parse_bound(config.get("max_date"))
    day = instant.date()
    if minimum is not None:
        bound_day, bound_instant = minimum
        if bound_day is not None:
            if day < bound_day:
                return False, "invalid", f"Date '{_clip(text)}' is before the minimum of {bound_day.isoformat()}."
        elif instant < bound_instant:
            return False, "invalid", f"Date '{_clip(text)}' is before the minimum of {config.get('min_date')}."
    if maximum is not None:
        bound_day, bound_instant = maximum
        if bound_day is not None:
            if day > bound_day:
                return False, "invalid", f"Date '{_clip(text)}' is after the maximum of {bound_day.isoformat()}."
        elif instant > bound_instant:
            return False, "invalid", f"Date '{_clip(text)}' is after the maximum of {config.get('max_date')}."
    return True, "", ""


def _eval_email(text: str | None, config: dict, duplicates: Counter, missing: bool):
    value = (text or "").strip()
    if _EMAIL_PATTERN.fullmatch(value):
        return True, "", ""
    return False, "invalid", f"Value '{_clip(text)}' is not a valid email address."


def _eval_whitespace(text: str | None, config: dict, duplicates: Counter, missing: bool):
    value = text or ""
    if value != value.strip():
        return False, "invalid", f"Value '{_clip(text)}' has leading or trailing whitespace."
    return True, "", ""


_EVALUATORS = {
    "required": _eval_required,
    "unique": _eval_unique,
    "type": _eval_type,
    "numeric_range": _eval_numeric_range,
    "length": _eval_length,
    "allowed_values": _eval_allowed_values,
    "pattern": _eval_pattern,
    "date_range": _eval_date_range,
    "email": _eval_email,
    "whitespace": _eval_whitespace,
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


def _parse_bound(value: object) -> tuple[object, datetime | None] | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if "T" not in text and len(text) <= 10:
        try:
            return datetime.fromisoformat(text).date(), None
        except ValueError:
            return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return None, parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def run_summary(run: ValidationRun) -> RunSummary:
    return RunSummary(
        id=run.id,
        dataset_id=run.dataset_id,
        rules_total=run.rules_total,
        rules_evaluated=run.rules_evaluated,
        rules_passed=run.rules_passed,
        rules_failed=run.rules_failed,
        records_evaluated=run.records_evaluated,
        cell_evaluations=run.cell_evaluations,
        total_failures=run.total_failures,
        pass_percentage=run.pass_percentage,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def failure_out(row: ValidationFailure) -> FailureOut:
    return FailureOut(
        id=row.id,
        run_id=row.run_id,
        rule_id=row.rule_id,
        rule_name=row.rule_name,
        column_index=row.column_index,
        column_name=row.column_name,
        row_index=row.row_index,
        row_number=row.row_index + 1,
        original_value=row.original_value,
        failure_kind=row.failure_kind,
        failure_reason=row.failure_reason,
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
