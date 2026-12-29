"""Helpers for safe CSV export."""

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_csv_cell(value: object) -> object:
    """Neutralize spreadsheet formula injection in exported text cells.

    Values beginning with characters that spreadsheet applications treat as
    formulas are prefixed with a single quote so they render as text.
    Non-string values (numbers, None) pass through unchanged.
    """
    if not isinstance(value, str):
        return value
    if value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value
