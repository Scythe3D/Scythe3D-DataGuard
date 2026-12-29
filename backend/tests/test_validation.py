import csv
import io

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import csv_content, post_upload


def upload(client, rows, filename="data.csv"):
    response = post_upload(client, csv_content(rows), filename)
    assert response.status_code == 201, response.text
    return response.json()


def create_rule(client, dataset_id, **overrides):
    payload = {
        "name": "Test rule",
        "description": "",
        "rule_type": "required",
        "column_index": 0,
        "config": {},
        "enabled": True,
    }
    payload.update(overrides)
    return client.post(f"/api/datasets/{dataset_id}/rules", json=payload)


def run_validation(client, dataset_id):
    response = client.post(f"/api/datasets/{dataset_id}/validations")
    assert response.status_code == 201, response.text
    return response.json()


def latest_detail(client, dataset_id, **params):
    response = client.get(f"/api/datasets/{dataset_id}/validations/latest", params=params)
    assert response.status_code == 200, response.text
    return response.json()


class TestRuleCrud:
    def test_create_list_get_update_delete_rule(self, client):
        dataset = upload(client, [["name", "age"], ["Ada", "30"]])
        dataset_id = dataset["id"]

        created = create_rule(
            client,
            dataset_id,
            name="Age required",
            description="Age must be present",
            rule_type="required",
            column_index=1,
        )
        assert created.status_code == 201, created.text
        rule = created.json()
        assert rule["name"] == "Age required"
        assert rule["column_name"] == "age"
        assert rule["enabled"] is True
        rule_id = rule["id"]

        listing = client.get(f"/api/datasets/{dataset_id}/rules")
        assert listing.status_code == 200
        assert [item["id"] for item in listing.json()["rules"]] == [rule_id]

        fetched = client.get(f"/api/datasets/{dataset_id}/rules/{rule_id}")
        assert fetched.status_code == 200
        assert fetched.json()["description"] == "Age must be present"

        updated = client.put(
            f"/api/datasets/{dataset_id}/rules/{rule_id}",
            json={
                "name": "Age required v2",
                "description": "updated",
                "rule_type": "numeric_range",
                "column_index": 1,
                "config": {"min": 0, "max": 120},
                "enabled": False,
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["rule_type"] == "numeric_range"
        assert updated.json()["config"] == {"min": 0.0, "max": 120.0}
        assert updated.json()["enabled"] is False

        toggled = client.patch(
            f"/api/datasets/{dataset_id}/rules/{rule_id}", json={"enabled": True}
        )
        assert toggled.status_code == 200
        assert toggled.json()["enabled"] is True

        deleted = client.delete(f"/api/datasets/{dataset_id}/rules/{rule_id}")
        assert deleted.status_code == 204
        assert client.get(f"/api/datasets/{dataset_id}/rules/{rule_id}").status_code == 404

    def test_invalid_rule_configurations_rejected(self, client):
        dataset = upload(client, [["name", "age"], ["Ada", "30"]])
        dataset_id = dataset["id"]

        bad_configs = [
            {"rule_type": "unknown_type", "config": {}},
            {"rule_type": "pattern", "config": {"pattern": "[unclosed"}},
            {"rule_type": "pattern", "config": {"pattern": "x" * 400}},
            {"rule_type": "pattern", "config": {"pattern": "^a$", "extra": 1}},
            {"rule_type": "numeric_range", "config": {"min": 10, "max": 5}},
            {"rule_type": "numeric_range", "config": {}},
            {"rule_type": "numeric_range", "config": {"min": "abc"}},
            {"rule_type": "length", "config": {"min": -1}},
            {"rule_type": "length", "config": {}},
            {"rule_type": "allowed_values", "config": {"values": []}},
            {"rule_type": "allowed_values", "config": {"values": ["a"], "other": 1}},
            {"rule_type": "type", "config": {"expected_type": "blob"}},
            {"rule_type": "date_range", "config": {"min_date": "not-a-date"}},
            {"rule_type": "date_range", "config": {"min_date": "2025-01-01", "max_date": "2024-01-01"}},
            {"rule_type": "required", "config": {"unexpected": True}},
        ]
        for overrides in bad_configs:
            response = create_rule(client, dataset_id, **overrides)
            assert response.status_code == 400, f"{overrides} -> {response.status_code}: {response.text}"

        out_of_range = create_rule(client, dataset_id, column_index=99)
        assert out_of_range.status_code == 400

        negative_index = client.post(
            f"/api/datasets/{dataset_id}/rules",
            json={
                "name": "bad",
                "description": "",
                "rule_type": "required",
                "column_index": -1,
                "config": {},
                "enabled": True,
            },
        )
        assert negative_index.status_code == 422

    def test_invalid_dataset_and_rule_ids(self, client):
        dataset = upload(client, [["a"], ["1"]])
        dataset_id = dataset["id"]
        rule = create_rule(client, dataset_id).json()

        assert client.get("/api/datasets/missing/rules").status_code == 404
        assert client.post("/api/datasets/missing/validations").status_code == 404
        assert client.get(f"/api/datasets/{dataset_id}/rules/missing").status_code == 404
        assert client.delete(f"/api/datasets/{dataset_id}/rules/missing").status_code == 404
        assert client.get(f"/api/datasets/{dataset_id}/validations/missing").status_code == 404
        assert client.get(f"/api/datasets/missing/validations/latest").status_code == 404
        assert client.get(f"/api/datasets/{dataset_id}/validations/missing/export").status_code == 404
        # Rule id must belong to the dataset in the path.
        other = upload(client, [["b"], ["2"]])
        assert client.get(f"/api/datasets/{other['id']}/rules/{rule['id']}").status_code == 404


class TestRuleTypes:
    def _single_result(self, client, dataset_id):
        detail = run_validation(client, dataset_id)
        assert len(detail["results"]) == 1
        return detail

    def test_required_rule(self, client):
        dataset = upload(client, [["name", "email"], ["Ada", "a@b.com"], ["Grace", ""], ["Alan", "c@d.com"]])
        rule = create_rule(client, dataset["id"], rule_type="required", column_index=1).json()
        detail = self._single_result(client, dataset["id"])

        result = detail["results"][0]
        assert result["records_evaluated"] == 3
        assert result["failing_records"] == 1
        assert result["passing_records"] == 2
        assert result["pass_percentage"] == pytest.approx(100 * 2 / 3)

        failure = detail["failures"][0]
        assert failure["rule_id"] == rule["id"]
        assert failure["column_name"] == "email"
        assert failure["row_index"] == 1
        assert failure["row_number"] == 2
        assert failure["original_value"] == ""
        assert failure["failure_kind"] == "missing"
        assert "Missing required" in failure["failure_reason"]
        assert detail["run"]["total_failures"] == 1
        assert detail["run"]["records_evaluated"] == 3

    def test_unique_rule(self, client):
        dataset = upload(client, [["code"], ["A"], ["A"], ["B"], ["A"]])
        create_rule(client, dataset["id"], rule_type="unique", column_index=0)
        detail = self._single_result(client, dataset["id"])

        result = detail["results"][0]
        assert result["records_evaluated"] == 4
        assert result["failing_records"] == 3
        kinds = {failure["failure_kind"] for failure in detail["failures"]}
        assert kinds == {"duplicate"}
        assert {failure["row_index"] for failure in detail["failures"]} == {0, 1, 3}
        assert all("appears 3 times" in failure["failure_reason"] for failure in detail["failures"])

    def test_type_rule_integer(self, client):
        dataset = upload(client, [["n"], ["1"], ["22"], ["x"], ["3.5"]])
        create_rule(client, dataset["id"], rule_type="type", column_index=0, config={"expected_type": "integer"})
        detail = self._single_result(client, dataset["id"])

        result = detail["results"][0]
        assert result["failing_records"] == 2
        assert {failure["original_value"] for failure in detail["failures"]} == {"x", "3.5"}
        assert all("not a valid integer" in failure["failure_reason"] for failure in detail["failures"])

    def test_type_rule_date_and_text(self, client):
        dataset = upload(client, [["d"], ["2024-01-01"], ["hello"], ["2024-02-30"]])
        create_rule(client, dataset["id"], name="dates", rule_type="type", column_index=0, config={"expected_type": "date"})
        create_rule(client, dataset["id"], name="text", rule_type="type", column_index=0, config={"expected_type": "text"})
        detail = run_validation(client, dataset["id"])

        by_name = {item["rule_name"]: item for item in detail["results"]}
        assert by_name["dates"]["failing_records"] == 2
        assert by_name["text"]["failing_records"] == 1
        assert by_name["text"]["passing_records"] == 2

    def test_numeric_range_boundaries(self, client):
        dataset = upload(client, [["n", "m"], ["5", "x"], ["10", "x"], ["20", "x"], ["25", "x"], ["", "x"]])
        create_rule(client, dataset["id"], rule_type="numeric_range", column_index=0, config={"min": 10, "max": 20})
        detail = self._single_result(client, dataset["id"])

        result = detail["results"][0]
        # Empty cell is missing and skipped; boundaries 10 and 20 pass.
        assert result["records_evaluated"] == 4
        assert result["failing_records"] == 2
        reasons = {failure["failure_reason"] for failure in detail["failures"]}
        assert any("below the minimum" in reason for reason in reasons)
        assert any("above the maximum" in reason for reason in reasons)
        assert {failure["original_value"] for failure in detail["failures"]} == {"5", "25"}

    def test_numeric_range_rejects_non_numeric(self, client):
        dataset = upload(client, [["n", "m"], ["abc", "x"], ["7", "x"]])
        create_rule(client, dataset["id"], rule_type="numeric_range", column_index=0, config={"min": 0})
        detail = self._single_result(client, dataset["id"])
        assert detail["results"][0]["failing_records"] == 1
        assert "not a number" in detail["failures"][0]["failure_reason"]

    def test_length_rule(self, client):
        dataset = upload(client, [["v"], ["ab"], ["abc"], ["a"], ["abcd"]])
        create_rule(client, dataset["id"], rule_type="length", column_index=0, config={"min": 2, "max": 3})
        detail = self._single_result(client, dataset["id"])

        result = detail["results"][0]
        assert result["failing_records"] == 2
        assert {failure["original_value"] for failure in detail["failures"]} == {"a", "abcd"}

    def test_allowed_values(self, client):
        dataset = upload(client, [["color"], ["red"], ["blue"], ["green"], ["RED"]])
        create_rule(client, dataset["id"], rule_type="allowed_values", column_index=0, config={"values": ["red", "blue"]})
        detail = self._single_result(client, dataset["id"])

        result = detail["results"][0]
        assert result["failing_records"] == 2
        assert {failure["original_value"] for failure in detail["failures"]} == {"green", "RED"}

    def test_pattern_rule(self, client):
        dataset = upload(client, [["code"], ["abc"], ["abc123"], ["123"], ["xyz"]])
        create_rule(client, dataset["id"], rule_type="pattern", column_index=0, config={"pattern": "^[a-z]+$"})
        detail = self._single_result(client, dataset["id"])

        result = detail["results"][0]
        assert result["failing_records"] == 2
        assert {failure["original_value"] for failure in detail["failures"]} == {"abc123", "123"}
        assert all("does not match pattern" in failure["failure_reason"] for failure in detail["failures"])

    def test_date_range(self, client):
        dataset = upload(
            client,
            [
                ["d"],
                ["2024-01-10"],
                ["2024-06-01"],
                ["2024-12-31"],
                ["bad-date"],
                ["2025-01-01"],
            ],
        )
        create_rule(
            client,
            dataset["id"],
            rule_type="date_range",
            column_index=0,
            config={"min_date": "2024-01-01", "max_date": "2024-12-31"},
        )
        detail = self._single_result(client, dataset["id"])

        result = detail["results"][0]
        assert result["records_evaluated"] == 5
        assert result["failing_records"] == 2
        by_value = {failure["original_value"]: failure for failure in detail["failures"]}
        assert "not a valid date" in by_value["bad-date"]["failure_reason"]
        assert "after the maximum" in by_value["2025-01-01"]["failure_reason"]

    def test_email_rule(self, client):
        dataset = upload(client, [["e"], ["a@b.com"], ["bad"], ["c@d.org"], ["x@y"]])
        create_rule(client, dataset["id"], rule_type="email", column_index=0)
        detail = self._single_result(client, dataset["id"])

        assert detail["results"][0]["failing_records"] == 2
        assert {failure["original_value"] for failure in detail["failures"]} == {"bad", "x@y"}

    def test_whitespace_rule(self, client):
        dataset = upload(client, [["v"], ["ok"], ["  pad"], ["trail "]])
        create_rule(client, dataset["id"], rule_type="whitespace", column_index=0)
        detail = self._single_result(client, dataset["id"])

        assert detail["results"][0]["failing_records"] == 2
        assert {failure["original_value"] for failure in detail["failures"]} == {"  pad", "trail "}
        assert all("whitespace" in failure["failure_reason"] for failure in detail["failures"])

    def test_disabled_rule_is_not_evaluated(self, client):
        dataset = upload(client, [["name", "email"], ["Ada", ""], ["Grace", "a@b.com"]])
        rule = create_rule(client, dataset["id"], rule_type="required", column_index=1).json()
        toggled = client.patch(f"/api/datasets/{dataset['id']}/rules/{rule['id']}", json={"enabled": False})
        assert toggled.status_code == 200

        detail = run_validation(client, dataset["id"])
        assert detail["run"]["rules_total"] == 1
        assert detail["run"]["rules_evaluated"] == 0
        assert detail["run"]["rules_failed"] == 0
        assert detail["run"]["total_failures"] == 0
        assert detail["results"] == []
        assert detail["failures"] == []

    def test_multiple_rules_same_and_across_columns(self, client):
        dataset = upload(
            client,
            [
                ["name", "age"],
                ["Ada", "30"],
                ["  ", "200"],
                ["Alan", "abc"],
            ],
        )
        dataset_id = dataset["id"]
        create_rule(client, dataset_id, name="name required", rule_type="required", column_index=0)
        create_rule(
            client,
            dataset_id,
            name="age range",
            rule_type="numeric_range",
            column_index=1,
            config={"min": 0, "max": 100},
        )
        detail = run_validation(client, dataset_id)

        assert len(detail["results"]) == 2
        run = detail["run"]
        assert run["rules_total"] == 2
        assert run["rules_evaluated"] == 2
        assert run["rules_failed"] == 2
        assert run["rules_passed"] == 0
        assert run["total_failures"] == 3
        # required: row 1 missing ("  " counts as missing); numeric_range: 200 above max, abc not a number.
        kinds = sorted(failure["failure_kind"] for failure in detail["failures"])
        assert kinds == ["invalid", "invalid", "missing"]
        # required evaluates all 3 rows; numeric_range evaluates the 3 non-missing ages.
        assert detail["run"]["cell_evaluations"] == 6


class TestRunsHistoryExport:
    def test_execution_history_and_latest(self, client):
        dataset = upload(client, [["v"], ["1"], ["x"]])
        dataset_id = dataset["id"]
        create_rule(client, dataset_id, rule_type="type", column_index=0, config={"expected_type": "integer"})

        first = run_validation(client, dataset_id)
        second = run_validation(client, dataset_id)
        assert first["run"]["id"] != second["run"]["id"]

        listing = client.get(f"/api/datasets/{dataset_id}/validations")
        assert listing.status_code == 200
        runs = listing.json()["runs"]
        assert len(runs) == 2
        assert runs[0]["id"] == second["run"]["id"]

        latest = latest_detail(client, dataset_id)
        assert latest["run"]["id"] == second["run"]["id"]
        assert latest["run"]["total_failures"] == 1

    def test_results_persist_across_application_restart(self, client):
        dataset = upload(client, [["v"], ["ok"], ["  bad"]])
        dataset_id = dataset["id"]
        rule = create_rule(client, dataset_id, rule_type="whitespace", column_index=0).json()
        run = run_validation(client, dataset_id)
        assert run["run"]["total_failures"] == 1

        restarted = TestClient(create_app())
        restarted.cookies.set("dg_session", client.cookies.get("dg_session") or "")
        rules = restarted.get(f"/api/datasets/{dataset_id}/rules")
        assert rules.status_code == 200
        assert [item["id"] for item in rules.json()["rules"]] == [rule["id"]]

        detail = restarted.get(f"/api/datasets/{dataset_id}/validations/{run['run']['id']}")
        assert detail.status_code == 200
        body = detail.json()
        assert body["run"]["total_failures"] == 1
        assert body["failures"][0]["failure_kind"] == "invalid"

        listing = restarted.get(f"/api/datasets/{dataset_id}/validations")
        assert len(listing.json()["runs"]) == 1

    def test_export_csv(self, client):
        dataset = upload(client, [["name", "age"], ["Ada", "30"], ["Grace", "old"], ["Alan", "40"]])
        dataset_id = dataset["id"]
        create_rule(client, dataset_id, name="Age is numeric", rule_type="type", column_index=1, config={"expected_type": "integer"})
        run = run_validation(client, dataset_id)
        run_id = run["run"]["id"]

        response = client.get(f"/api/datasets/{dataset_id}/validations/{run_id}/export")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        assert "attachment" in response.headers["content-disposition"]

        rows = list(csv.reader(io.StringIO(response.text)))
        assert rows[0] == ["dataset_id", "rule_name", "column_name", "row_number", "original_value", "failure_reason"]
        assert len(rows) == 2
        assert rows[1][0] == dataset_id
        assert rows[1][1] == "Age is numeric"
        assert rows[1][2] == "age"
        assert rows[1][3] == "2"
        assert rows[1][4] == "old"
        assert "not a valid integer" in rows[1][5]

    def test_dataset_delete_removes_validation_data(self, client):
        dataset = upload(client, [["v"], ["x"]])
        dataset_id = dataset["id"]
        create_rule(client, dataset_id, rule_type="type", column_index=0, config={"expected_type": "integer"})
        run_validation(client, dataset_id)

        assert client.delete(f"/api/datasets/{dataset_id}").status_code == 204
        assert client.get(f"/api/datasets/{dataset_id}/rules").status_code == 404
        assert client.get(f"/api/datasets/{dataset_id}/validations").status_code == 404


class TestFailureInspection:
    def test_filters_and_search(self, client):
        dataset = upload(
            client,
            [
                ["name", "age"],
                ["Ada", "30"],
                ["Grace", "old"],
                ["  ", "200"],
                ["Alan", "40"],
            ],
        )
        dataset_id = dataset["id"]
        name_rule = create_rule(client, dataset_id, name="name required", rule_type="required", column_index=0).json()
        age_rule = create_rule(
            client,
            dataset_id,
            name="age range",
            rule_type="numeric_range",
            column_index=1,
            config={"min": 0, "max": 100},
        ).json()
        run = run_validation(client, dataset_id)
        run_id = run["run"]["id"]

        # Failures: name required -> row 2 missing; age range -> "old" invalid, 200 above max.
        all_detail = latest_detail(client, dataset_id, limit=100)
        assert all_detail["failures_total"] == 3

        by_column = latest_detail(client, dataset_id, column_index=1)
        assert by_column["failures_total"] == 2
        assert {failure["column_name"] for failure in by_column["failures"]} == {"age"}

        by_rule = latest_detail(client, dataset_id, rule_id=name_rule["id"])
        assert by_rule["failures_total"] == 1
        assert by_rule["failures"][0]["failure_kind"] == "missing"

        by_kind = latest_detail(client, dataset_id, failure_kind="invalid")
        assert by_kind["failures_total"] == 2

        missing_only = latest_detail(client, dataset_id, failure_kind="missing")
        assert missing_only["failures_total"] == 1
        assert missing_only["failures"][0]["rule_name"] == "name required"

        searched = latest_detail(client, dataset_id, search="old")
        assert searched["failures_total"] == 1
        assert searched["failures"][0]["original_value"] == "old"

        searched_reason = latest_detail(client, dataset_id, search="above the maximum")
        assert searched_reason["failures_total"] == 1
        assert searched_reason["failures"][0]["original_value"] == "200"

        assert age_rule["id"] != name_rule["id"]

        bad_kind = client.get(f"/api/datasets/{dataset_id}/validations/{run_id}", params={"failure_kind": "bogus"})
        assert bad_kind.status_code == 400

        paged = latest_detail(client, dataset_id, limit=1, offset=1)
        assert paged["failures_total"] == 3
        assert paged["failures_returned"] == 1
        assert len(paged["failures"]) == 1
