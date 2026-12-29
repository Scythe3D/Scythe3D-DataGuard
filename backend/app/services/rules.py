import json
import math
import re
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models.dataset import Dataset
from app.models.validation import ValidationRule
from app.services.datasets import DatasetService
from app.services.errors import RuleConfigError, RuleNotFoundError
from app.services.profiling import _BOOLEAN_VALUES, _DATE_PATTERN, _INTEGER_PATTERN, _NUMERIC_PATTERN, _to_text
from app.services.regex_safety import RegexSafetyError, compile_safe_pattern

RULE_TYPES = {
    "required",
    "unique",
    "type",
    "numeric_range",
    "length",
    "allowed_values",
    "pattern",
    "date_range",
    "email",
    "whitespace",
}

EXPECTED_TYPES = {"integer", "number", "text", "date", "boolean"}
_MAX_ALLOWED_VALUES = 500
_MAX_ALLOWED_VALUE_LENGTH = 500
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def column_names_for(dataset: Dataset) -> list[str]:
    try:
        names = json.loads(dataset.column_names)
    except (TypeError, json.JSONDecodeError):
        names = []
    return [str(name) for name in names] if isinstance(names, list) else []


def validate_rule_config(rule_type: str, config: object) -> dict:
    if rule_type not in RULE_TYPES:
        raise RuleConfigError(f"Unknown rule type '{rule_type}'.")
    if not isinstance(config, dict):
        raise RuleConfigError("Rule configuration must be an object.")

    if rule_type in {"required", "unique", "email", "whitespace"}:
        _reject_unknown_keys(config, set())
        return {}
    if rule_type == "type":
        _reject_unknown_keys(config, {"expected_type"})
        expected = config.get("expected_type")
        if expected not in EXPECTED_TYPES:
            raise RuleConfigError(
                "Type rules require 'expected_type' to be one of: " + ", ".join(sorted(EXPECTED_TYPES)) + "."
            )
        return {"expected_type": expected}
    if rule_type == "numeric_range":
        _reject_unknown_keys(config, {"min", "max"})
        minimum = _optional_number(config.get("min"), "min")
        maximum = _optional_number(config.get("max"), "max")
        if minimum is None and maximum is None:
            raise RuleConfigError("Numeric range rules require at least one of 'min' or 'max'.")
        if minimum is not None and maximum is not None and minimum > maximum:
            raise RuleConfigError("Numeric range 'min' cannot be greater than 'max'.")
        return {"min": minimum, "max": maximum}
    if rule_type == "length":
        _reject_unknown_keys(config, {"min", "max"})
        minimum = _optional_int(config.get("min"), "min", minimum=0)
        maximum = _optional_int(config.get("max"), "max", minimum=0)
        if minimum is None and maximum is None:
            raise RuleConfigError("Length rules require at least one of 'min' or 'max'.")
        if minimum is not None and maximum is not None and minimum > maximum:
            raise RuleConfigError("Length 'min' cannot be greater than 'max'.")
        return {"min": minimum, "max": maximum}
    if rule_type == "allowed_values":
        _reject_unknown_keys(config, {"values"})
        values = config.get("values")
        if not isinstance(values, list) or not values:
            raise RuleConfigError("Allowed-values rules require a non-empty 'values' list.")
        if len(values) > _MAX_ALLOWED_VALUES:
            raise RuleConfigError(f"Allowed-values lists are limited to {_MAX_ALLOWED_VALUES} entries.")
        normalized = []
        for value in values:
            if isinstance(value, bool) or value is None or isinstance(value, (dict, list)):
                raise RuleConfigError("Allowed values must be strings, numbers, or booleans.")
            text = str(value)
            if len(text) > _MAX_ALLOWED_VALUE_LENGTH:
                raise RuleConfigError("Allowed values are limited to 500 characters each.")
            normalized.append(text)
        if not normalized:
            raise RuleConfigError("Allowed-values rules require a non-empty 'values' list.")
        return {"values": normalized}
    if rule_type == "pattern":
        _reject_unknown_keys(config, {"pattern"})
        pattern = config.get("pattern")
        if not isinstance(pattern, str) or not pattern.strip():
            raise RuleConfigError("Pattern rules require a non-empty 'pattern' string.")
        try:
            compile_safe_pattern(pattern)
        except RegexSafetyError as exc:
            raise RuleConfigError(str(exc)) from exc
        return {"pattern": pattern}
    if rule_type == "date_range":
        _reject_unknown_keys(config, {"min_date", "max_date"})
        minimum = _optional_date(config.get("min_date"), "min_date")
        maximum = _optional_date(config.get("max_date"), "max_date")
        if minimum is None and maximum is None:
            raise RuleConfigError("Date range rules require at least one of 'min_date' or 'max_date'.")
        if minimum is not None and maximum is not None and minimum > maximum:
            raise RuleConfigError("Date range 'min_date' cannot be after 'max_date'.")
        return {"min_date": minimum, "max_date": maximum}
    raise RuleConfigError(f"Unknown rule type '{rule_type}'.")


def _reject_unknown_keys(config: dict, allowed: set[str]) -> None:
    unknown = sorted(set(config) - allowed)
    if unknown:
        raise RuleConfigError(f"Unsupported configuration keys: {', '.join(unknown)}.")


def _optional_number(value: object, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RuleConfigError(f"'{field}' must be a number.")
    result = float(value)
    if not math.isfinite(result):
        raise RuleConfigError(f"'{field}' must be a finite number.")
    return result


def _optional_int(value: object, field: str, *, minimum: int) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuleConfigError(f"'{field}' must be an integer.")
    if value < minimum:
        raise RuleConfigError(f"'{field}' must be at least {minimum}.")
    return value


def _optional_date(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise RuleConfigError(f"'{field}' must be an ISO date or datetime string.")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuleConfigError(f"'{field}' is not a valid ISO date: {value}") from exc
    return parsed.date().isoformat() if parsed.time() == datetime.min.time() else parsed.isoformat()


class RuleService:
    def __init__(self, settings=None):
        self.datasets = DatasetService(settings)

    def list_rules(self, db: Session, dataset_id: str) -> list[ValidationRule]:
        self.datasets.get_dataset(db, dataset_id)
        return (
            db.query(ValidationRule)
            .filter(ValidationRule.dataset_id == dataset_id)
            .order_by(ValidationRule.created_at.asc(), ValidationRule.id.asc())
            .all()
        )

    def get_rule(self, db: Session, dataset_id: str, rule_id: str) -> ValidationRule:
        self.datasets.get_dataset(db, dataset_id)
        rule = db.get(ValidationRule, rule_id)
        if rule is None or rule.dataset_id != dataset_id:
            raise RuleNotFoundError("Validation rule not found.")
        return rule

    def create_rule(
        self,
        db: Session,
        dataset_id: str,
        *,
        name: str,
        description: str,
        rule_type: str,
        column_index: int,
        config: dict,
        enabled: bool,
    ) -> ValidationRule:
        dataset = self.datasets.get_dataset(db, dataset_id)
        column_count = len(column_names_for(dataset))
        if column_index >= column_count:
            raise RuleConfigError(f"Column index {column_index} is out of range for this dataset.")
        normalized = validate_rule_config(rule_type, config)
        now = _utc_now()
        rule = ValidationRule(
            id=str(uuid4()),
            dataset_id=dataset_id,
            name=name.strip(),
            description=description.strip(),
            rule_type=rule_type,
            column_index=column_index,
            config=json.dumps(normalized, ensure_ascii=False),
            enabled=enabled,
            created_at=now,
            updated_at=now,
        )
        db.add(rule)
        db.commit()
        db.refresh(rule)
        return rule

    def update_rule(
        self,
        db: Session,
        dataset_id: str,
        rule_id: str,
        *,
        name: str,
        description: str,
        rule_type: str,
        column_index: int,
        config: dict,
        enabled: bool,
    ) -> ValidationRule:
        rule = self.get_rule(db, dataset_id, rule_id)
        dataset = self.datasets.get_dataset(db, dataset_id)
        column_count = len(column_names_for(dataset))
        if column_index >= column_count:
            raise RuleConfigError(f"Column index {column_index} is out of range for this dataset.")
        normalized = validate_rule_config(rule_type, config)
        rule.name = name.strip()
        rule.description = description.strip()
        rule.rule_type = rule_type
        rule.column_index = column_index
        rule.config = json.dumps(normalized, ensure_ascii=False)
        rule.enabled = enabled
        rule.updated_at = _utc_now()
        db.commit()
        db.refresh(rule)
        return rule

    def set_enabled(self, db: Session, dataset_id: str, rule_id: str, enabled: bool) -> ValidationRule:
        rule = self.get_rule(db, dataset_id, rule_id)
        rule.enabled = enabled
        rule.updated_at = _utc_now()
        db.commit()
        db.refresh(rule)
        return rule

    def delete_rule(self, db: Session, dataset_id: str, rule_id: str) -> None:
        rule = self.get_rule(db, dataset_id, rule_id)
        db.delete(rule)
        db.commit()


def rule_config(rule: ValidationRule) -> dict:
    try:
        value = json.loads(rule.config or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
