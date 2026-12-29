import csv
import io

from tests.helpers import csv_content, post_upload


def _dataset_id(client, rows: list[list[object]], filename: str = "data.csv") -> str:
    response = post_upload(client, csv_content(rows), filename=filename)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _seed_analysis(client, dataset_id: str) -> tuple[str, str]:
    """Create one validation rule + run and one anomaly config + run."""
    client.post(
        f"/api/datasets/{dataset_id}/rules",
        json={
            "name": "Score required",
            "description": "",
            "rule_type": "required",
            "column_index": 0,
            "config": {},
            "enabled": True,
        },
    )
    vrun = client.post(f"/api/datasets/{dataset_id}/validations").json()["run"]
    client.post(
        f"/api/datasets/{dataset_id}/anomaly-configs",
        json={"column_index": 0, "method": "iqr", "params": {}, "enabled": True},
    )
    arun = client.post(f"/api/datasets/{dataset_id}/anomaly-runs").json()["run"]
    return vrun["id"], arun["id"]


def test_report_contains_all_sections(client):
    values = [str(10 + i) for i in range(16)] + ["9999"]
    rows = [["score", "amount"]]
    rows += [[v, "x"] for v in values[:8]]
    rows += [["", "y"] for _ in range(4)]
    rows += [[v, "z"] for v in values[8:]]
    dataset_id = _dataset_id(client, rows)
    vrun_id, arun_id = _seed_analysis(client, dataset_id)

    response = client.get(f"/api/datasets/{dataset_id}/report")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "attachment" in response.headers["content-disposition"]
    html = response.text
    assert "DataGuard data quality report" in html
    assert "Dataset" in html and "Column profile" in html
    assert "Validation" in html and "Anomaly detection" in html
    assert "Method notes" in html
    assert "9999" in html  # anomaly original value
    assert vrun_id in html and arun_id in html


def test_report_uses_selected_runs(client):
    values = [str(10 + i) for i in range(16)] + ["9999"]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    vrun_id, arun_id = _seed_analysis(client, dataset_id)
    # A second validation run exists; the report must honor explicit selection.
    second = client.post(f"/api/datasets/{dataset_id}/validations").json()["run"]

    response = client.get(
        f"/api/datasets/{dataset_id}/report",
        params={"validation_run_id": vrun_id, "anomaly_run_id": arun_id},
    )
    assert response.status_code == 200
    assert vrun_id in response.text
    assert second["id"] not in response.text

    # Unknown run ids produce a clear 404.
    assert client.get(
        f"/api/datasets/{dataset_id}/report", params={"validation_run_id": "nope"}
    ).status_code == 404
    assert client.get(
        f"/api/datasets/{dataset_id}/report", params={"anomaly_run_id": "nope"}
    ).status_code == 404


def test_report_without_runs(client):
    dataset_id = _dataset_id(client, [["a", "b"], ["1", "2"], ["3", "4"]])
    response = client.get(f"/api/datasets/{dataset_id}/report")
    assert response.status_code == 200
    assert "No validation runs recorded" in response.text
    assert "No anomaly detection runs recorded" in response.text


def test_report_escapes_html_in_values(client):
    dataset_id = _dataset_id(client, [["v"], ["<script>alert(1)</script>"], ["ok"], ["ok2"], ["ok3"], ["ok4"], ["ok5"]])
    client.post(
        f"/api/datasets/{dataset_id}/rules",
        json={
            "name": "<b>bold</b>",
            "description": "",
            "rule_type": "type",
            "column_index": 0,
            "config": {"expected_type": "integer"},
            "enabled": True,
        },
    )
    client.post(f"/api/datasets/{dataset_id}/validations")
    response = client.get(f"/api/datasets/{dataset_id}/report")
    assert response.status_code == 200
    assert "<script>alert(1)</script>" not in response.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in response.text
    assert "&lt;b&gt;bold&lt;/b&gt;" in response.text


def test_report_invalid_dataset(client):
    assert client.get("/api/datasets/nope/report").status_code == 404


def test_validation_export_neutralizes_formula_cells(client):
    dataset_id = _dataset_id(client, [["v"], ["=1+1"], ["ok"], ["ok2"], ["ok3"], ["ok4"], ["ok5"]])
    client.post(
        f"/api/datasets/{dataset_id}/rules",
        json={
            "name": "Not formula",
            "description": "",
            "rule_type": "pattern",
            "column_index": 0,
            "config": {"pattern": "zzz-no-match"},
            "enabled": True,
        },
    )
    run_id = client.post(f"/api/datasets/{dataset_id}/validations").json()["run"]["id"]
    response = client.get(f"/api/datasets/{dataset_id}/validations/{run_id}/export")
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.text)))
    values = [row[4] for row in rows[1:]]
    assert "'=1+1" in values
    assert "ok" in values  # plain values untouched


def test_anomaly_export_neutralizes_formula_cells(client):
    dataset_id = _dataset_id(
        client,
        [["cat"], *([["common"]] * 20 + [["=1+1"]])],
        filename="cats.csv",
    )
    client.post(
        f"/api/datasets/{dataset_id}/anomaly-configs",
        json={
            "column_index": 0,
            "method": "frequency",
            "params": {"max_count": 2, "max_percentage": 50.0, "min_rows": 5},
            "enabled": True,
        },
    )
    run_id = client.post(f"/api/datasets/{dataset_id}/anomaly-runs").json()["run"]["id"]
    response = client.get(f"/api/datasets/{dataset_id}/anomaly-runs/{run_id}/export")
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.text)))
    flagged = [row for row in rows[1:] if row[4] == "'=1+1" or row[4] == "=1+1"]
    assert flagged, "expected the formula-like value in export"
    assert all(row[4].startswith("'") for row in flagged)
