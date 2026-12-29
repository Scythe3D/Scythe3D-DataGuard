import json

import pytest

from app.models.validation import ValidationRule
from app.services.regex_safety import RegexSafetyError, compile_safe_pattern, is_safe_pattern
from tests.helpers import csv_content, post_upload


def upload(client, rows):
    response = post_upload(client, csv_content(rows), "data.csv")
    assert response.status_code == 201, response.text
    return response.json()


def create_pattern_rule(client, dataset_id, pattern):
    return client.post(
        f"/api/datasets/{dataset_id}/rules",
        json={
            "name": "Pattern rule",
            "description": "",
            "rule_type": "pattern",
            "column_index": 0,
            "config": {"pattern": pattern},
            "enabled": True,
        },
    )


SAFE_PATTERNS = [
    "^[a-z]+$",
    "^[A-Z]{3}-\\d{4}$",
    r"\d{4}-\d{2}-\d{2}",
    "(foo|bar)",
    "a.c",
    "[A-Z]{3}",
    "(?i)hello",
    "^.{1,50}$",
    "(ab)+",
    "(a|b)",
    "colou?r",
    "\\b\\w+@example\\.com\\b",
    "(ab?c)+",
    "x{2,10}",
    "(abc){2}",
    "(?=abc)abc",
    "foo(?!bar)",
    "[()+*?|]",
    "a\\+b",
]

UNSAFE_PATTERNS = [
    "(a+)+",
    "(a*)*",
    "(a+)*",
    "(.*)*",
    "(a|aa)+",
    "(a|b)+",
    "(\\d+){2,}",
    "(a{2})+",
    "((a+)) +".replace(" ", ""),
    "(a+)+$",
    "^(a|a)*$",
    "(x+x+)+y",
    "(a|b){20}",
    "(a|b){2,}",
    "(a+){11}",
    "(a+)++",
]

INVALID_PATTERNS = [
    "[unclosed",
    "(a",
    "a{2,1}",
    "*abc",
]


class TestSafePatterns:
    @pytest.mark.parametrize("pattern", SAFE_PATTERNS)
    def test_safe_patterns_compile(self, pattern):
        assert is_safe_pattern(pattern)
        compiled = compile_safe_pattern(pattern)
        assert compiled.pattern == pattern

    def test_existing_rule_patterns_still_work(self):
        # Patterns used by earlier phases/tests must remain valid.
        for pattern in ["^[a-z]+$", "^[A-Z]{3}-\\d{4}$"]:
            assert is_safe_pattern(pattern)


class TestUnsafePatterns:
    @pytest.mark.parametrize("pattern", UNSAFE_PATTERNS)
    def test_nested_and_ambiguous_repeats_rejected(self, pattern):
        assert not is_safe_pattern(pattern)
        with pytest.raises(RegexSafetyError):
            compile_safe_pattern(pattern)

    @pytest.mark.parametrize("pattern", INVALID_PATTERNS)
    def test_invalid_syntax_rejected(self, pattern):
        with pytest.raises(RegexSafetyError):
            compile_safe_pattern(pattern)

    def test_backreferences_rejected(self):
        for pattern in [r"(a)\1", r"(?P<word>a)(?P=word)", r"(a|b)\2"]:
            assert not is_safe_pattern(pattern)

    def test_excessive_repetition_rejected(self):
        for pattern in ["a{2000}", "a{1,5000}", ".{0,1001}", "x{1001}"]:
            assert not is_safe_pattern(pattern)
        assert is_safe_pattern("a{1000}")
        assert is_safe_pattern(".{0,1000}")

    def test_pattern_length_limit(self):
        assert not is_safe_pattern("a" * 301)
        assert is_safe_pattern("a" * 300)

    def test_risk_signals_do_not_false_positive(self):
        # Quantifier-looking characters inside classes or escaped are safe.
        assert is_safe_pattern("[a+*]{2}")
        assert is_safe_pattern(r"a\+\*b")
        assert is_safe_pattern("[{2}]")


class TestApiEnforcement:
    def test_unsafe_patterns_rejected_on_create(self, client):
        dataset = upload(client, [["code"], ["abc"]])
        dataset_id = dataset["id"]
        for pattern in ["(a+)+", "(a|aa)+", "(a|b){20}", r"(a)\1", "a{2000}"]:
            response = create_pattern_rule(client, dataset_id, pattern)
            assert response.status_code == 400, f"{pattern} -> {response.status_code}: {response.text}"
            assert "detail" in response.json()

    def test_unsafe_patterns_rejected_on_update(self, client):
        dataset = upload(client, [["code"], ["abc"]])
        dataset_id = dataset["id"]
        rule = create_pattern_rule(client, dataset_id, "^[a-z]+$").json()
        assert rule["id"]

        response = client.put(
            f"/api/datasets/{dataset_id}/rules/{rule['id']}",
            json={
                "name": "Pattern rule",
                "description": "",
                "rule_type": "pattern",
                "column_index": 0,
                "config": {"pattern": "(a+)+"},
                "enabled": True,
            },
        )
        assert response.status_code == 400

        # Original safe config is untouched.
        fetched = client.get(f"/api/datasets/{dataset_id}/rules/{rule['id']}")
        assert fetched.json()["config"]["pattern"] == "^[a-z]+$"

    def test_safe_patterns_accepted_and_executed(self, client):
        dataset = upload(client, [["code"], ["abc"], ["ABC"], ["123"]])
        dataset_id = dataset["id"]
        response = create_pattern_rule(client, dataset_id, "^[a-z]+$")
        assert response.status_code == 201, response.text

        run = client.post(f"/api/datasets/{dataset_id}/validations")
        assert run.status_code == 201, run.text
        detail = run.json()
        assert detail["results"][0]["failing_records"] == 2
        assert detail["run"]["total_failures"] == 2

    def test_unsafe_rule_cannot_execute_even_if_written_directly(self, client, db_session):
        """A pattern bypassing API validation still fails closed at execution time."""
        dataset = upload(client, [["code"], ["abc"], ["aaa"]])
        dataset_id = dataset["id"]

        # Insert an unsafe rule directly, bypassing RuleService validation.
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        rule = ValidationRule(
            id="unsafe-rule-1",
            dataset_id=dataset_id,
            name="Unsafe",
            description="",
            rule_type="pattern",
            column_index=0,
            config=json.dumps({"pattern": "(a+)+"}),
            enabled=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(rule)
        db_session.commit()

        run = client.post(f"/api/datasets/{dataset_id}/validations")
        assert run.status_code == 201, run.text
        detail = run.json()
        result = detail["results"][0]
        assert result["failing_records"] == 2
        assert all("safety policy" in failure["failure_reason"] for failure in detail["failures"])
