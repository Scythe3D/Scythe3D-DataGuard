"""Conservative regular-expression safety checks for validation rules.

Python's ``re`` engine has no match timeout, so patterns that allow
exponential backtracking can pin a CPU core. This module rejects the
constructs that make that possible instead of relying on pattern length
alone.

Supported syntax is whatever ``re`` supports, minus:

- Backreferences (``\\1`` … ``\\9`` and ``(?P=name)``).
- Repetition bounds above ``MAX_REPEAT`` (1000).
- Repeated groups (``*``, ``+``, or ``{m,n}`` with an absent/large upper
  bound) whose body contains another quantifier or an alternation. This
  rejects nested-quantifier patterns such as ``(a+)+`` and ambiguous
  alternations such as ``(a|aa)+``.

Everything else that ``re`` accepts — anchors, classes, non-capturing and
named groups, lookaheads/lookbehinds, inline flags, bounded repeats —
continues to work.
"""

import re

MAX_PATTERN_LENGTH = 300
MAX_REPEAT = 1000
# A group repeated more than this many times with a risky body is rejected.
_GROUP_REPEAT_LIMIT = 10

_QUANTIFIER_AT = re.compile(r"(?:[+*?]|\{(\d*)(?:,(\d*))?\})")
_EXPLICIT_REPEAT = re.compile(r"\{(\d+)(?:,(\d*))?\}")


class RegexSafetyError(ValueError):
    """Raised when a pattern is invalid or unsafe to execute."""


def compile_safe_pattern(pattern: str) -> re.Pattern[str]:
    """Validate and compile a pattern, raising ``RegexSafetyError`` on failure."""
    if not isinstance(pattern, str) or not pattern.strip():
        raise RegexSafetyError("Pattern must be a non-empty string.")
    if len(pattern) > MAX_PATTERN_LENGTH:
        raise RegexSafetyError(f"Patterns are limited to {MAX_PATTERN_LENGTH} characters.")
    _check_constructs(pattern)
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise RegexSafetyError(f"Invalid regular expression: {exc}") from exc


def is_safe_pattern(pattern: str) -> bool:
    try:
        compile_safe_pattern(pattern)
    except RegexSafetyError:
        return False
    return True


def _check_constructs(pattern: str) -> None:
    stack: list[int] = []
    i = 0
    n = len(pattern)
    in_class = False
    class_open = -1

    while i < n:
        char = pattern[i]

        if char == "\\":
            following = pattern[i + 1] if i + 1 < n else ""
            if following.isdigit() and following != "0":
                raise RegexSafetyError("Backreferences (\\1, \\2, ...) are not supported.")
            if following == "P" and pattern[i + 2 : i + 3] == "=":
                raise RegexSafetyError("Named backreferences (?P=name) are not supported.")
            i += 2
            continue

        if in_class:
            if char == "]" and i > class_open + 1:
                in_class = False
            i += 1
            continue

        if char == "[":
            in_class = True
            class_open = i
            i += 1
            continue

        if char == "(":
            if pattern[i + 1 : i + 3] == "?P" and pattern[i + 3 : i + 4] == "=":
                raise RegexSafetyError("Named backreferences (?P=name) are not supported.")
            stack.append(i)
            i += 1
            continue

        if char == ")":
            if stack:
                open_index = stack.pop()
                _check_group_repeat(pattern, open_index, i)
            i += 1
            continue

        if char == "{":
            match = _EXPLICIT_REPEAT.match(pattern, i)
            if match:
                inner = match.group(0)[1:-1]
                if "," in inner:
                    upper_text = inner.split(",", 1)[1]
                    upper = int(upper_text) if upper_text else None
                else:
                    upper = int(inner)
                if upper is not None and upper > MAX_REPEAT:
                    raise RegexSafetyError(f"Repetition bounds above {MAX_REPEAT} are not allowed.")
                i = match.end()
                continue
            i += 1
            continue

        i += 1


def _check_group_repeat(pattern: str, open_index: int, close_index: int) -> None:
    """Inspect the quantifier following a group and its body for risk."""
    position = close_index + 1
    if position >= len(pattern):
        return
    quantifier = _QUANTIFIER_AT.match(pattern, position)
    if not quantifier:
        return

    token = quantifier.group(0)
    if token == "?" or token == "{0,1}" or token == "{1}":
        return  # bounded to at most one occurrence: not a repetition risk

    risky = token in {"*", "+"}
    if not risky and token.startswith("{"):
        body = quantifier.group(0)[1:-1]
        if "," in body:
            upper = body.split(",", 1)[1]
            risky = upper == "" or (upper.isdigit() and int(upper) > _GROUP_REPEAT_LIMIT)
        else:
            risky = int(body) > _GROUP_REPEAT_LIMIT if body.isdigit() else False
    if not risky:
        return

    group_body = pattern[open_index + 1 : close_index]
    if _body_has_risk(group_body):
        raise RegexSafetyError(
            "Repeated groups containing quantifiers or alternations can backtrack "
            "exponentially and are not allowed (for example '(a+)+')."
        )


def _body_has_risk(body: str) -> bool:
    """Scan a group body for inner quantifiers or alternations."""
    i = 0
    n = len(body)
    in_class = False
    class_open = -1
    while i < n:
        char = body[i]
        if char == "\\":
            i += 2
            continue
        if in_class:
            if char == "]" and i > class_open + 1:
                in_class = False
            i += 1
            continue
        if char == "[":
            in_class = True
            class_open = i
            i += 1
            continue
        if char in {"*", "+", "|"}:
            return True
        if char == "{":
            if _EXPLICIT_REPEAT.match(body, i):
                return True
        i += 1
    return False
