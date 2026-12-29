import csv
import io

from sqlalchemy.orm import Session

from app.models import AnomalyConfig, AnomalyResult, AnomalyRun
from app.services.anomalies import AnomalyService
from tests.helpers import csv_content, post_upload


def _dataset_id(client, rows: list[list[object]], filename: str = "data.csv") -> str:
    response = post_upload(client, csv_content(rows), filename=filename)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _create_config(client, dataset_id: str, column_index: int, method: str, params: dict | None = None, enabled: bool = True):
    response = client.post(
        f"/api/datasets/{dataset_id}/anomaly-configs",
        json={"column_index": column_index, "method": method, "params": params or {}, "enabled": enabled},
    )
    return response


def _run(client, dataset_id: str):
    return client.post(f"/api/datasets/{dataset_id}/anomaly-runs")


# ---------- configuration ----------


def test_methods_endpoint_lists_all_methods(client):
    dataset_id = _dataset_id(client, [["a"], ["1"], ["2"]])
    response = client.get(f"/api/datasets/{dataset_id}/anomaly-methods")
    assert response.status_code == 200
    methods = {item["method"] for item in response.json()["methods"]}
    assert methods == {"iqr", "zscore", "modified_zscore", "frequency", "date_anomaly"}
    iqr = next(item for item in response.json()["methods"] if item["method"] == "iqr")
    assert "integer" in iqr["applicable_types"] and "text" not in iqr["applicable_types"]
    assert iqr["params"][0]["default"] == 1.5


def test_create_config_normalizes_params(client):
    dataset_id = _dataset_id(client, [["v"], ["1"], ["2"], ["3"], ["4"], ["5"]])
    response = _create_config(client, dataset_id, 0, "iqr", {"multiplier": 2.0})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["method"] == "iqr"
    assert body["params"]["multiplier"] == 2.0
    assert body["column_name"] == "v"
    assert body["inferred_type"] == "integer"


def test_create_config_applies_defaults(client):
    dataset_id = _dataset_id(client, [["v"], ["1"], ["2"], ["3"], ["4"], ["5"]])
    response = _create_config(client, dataset_id, 0, "zscore", {})
    assert response.status_code == 201
    assert response.json()["params"]["threshold"] == 3.0


def test_create_config_rejects_incompatible_method(client):
    dataset_id = _dataset_id(client, [["name"], ["alice"], ["bob"], ["carol"]])
    response = _create_config(client, dataset_id, 0, "iqr", {})
    assert response.status_code == 400
    assert "not applicable" in response.json()["detail"]


def test_create_config_rejects_unknown_method_and_bad_params(client):
    dataset_id = _dataset_id(client, [["v"], ["1"], ["2"], ["3"], ["4"], ["5"]])
    assert _create_config(client, dataset_id, 0, "bogus", {}).status_code == 400
    assert _create_config(client, dataset_id, 0, "iqr", {"multiplier": "high"}).status_code == 400
    assert _create_config(client, dataset_id, 0, "iqr", {"bogus": 1}).status_code == 400
    assert _create_config(client, dataset_id, 0, "iqr", {"multiplier": 0}).status_code == 400
    assert _create_config(client, dataset_id, 0, "iqr", {"multiplier": 99}).status_code == 400


def test_duplicate_column_method_config_conflicts(client):
    dataset_id = _dataset_id(client, [["v"], ["1"], ["2"], ["3"], ["4"], ["5"]])
    assert _create_config(client, dataset_id, 0, "iqr", {}).status_code == 201
    assert _create_config(client, dataset_id, 0, "iqr", {"multiplier": 3}).status_code == 409
    # A different method on the same column is allowed.
    assert _create_config(client, dataset_id, 0, "zscore", {}).status_code == 201


def test_config_out_of_range_column_rejected(client):
    dataset_id = _dataset_id(client, [["v"], ["1"], ["2"]])
    response = _create_config(client, dataset_id, 5, "iqr", {})
    assert response.status_code == 400


def test_config_update_toggle_delete(client):
    dataset_id = _dataset_id(client, [["v"], ["1"], ["2"], ["3"], ["4"], ["5"]])
    created = _create_config(client, dataset_id, 0, "iqr", {"multiplier": 1.5}).json()
    config_id = created["id"]

    updated = client.put(
        f"/api/datasets/{dataset_id}/anomaly-configs/{config_id}",
        json={"column_index": 0, "method": "iqr", "params": {"multiplier": 2.5}, "enabled": True},
    )
    assert updated.status_code == 200
    assert updated.json()["params"]["multiplier"] == 2.5

    toggled = client.patch(
        f"/api/datasets/{dataset_id}/anomaly-configs/{config_id}",
        json={"enabled": False},
    )
    assert toggled.status_code == 200 and toggled.json()["enabled"] is False

    assert client.delete(f"/api/datasets/{dataset_id}/anomaly-configs/{config_id}").status_code == 204
    assert client.get(f"/api/datasets/{dataset_id}/anomaly-configs").json()["configs"] == []


def test_config_invalid_ids(client):
    dataset_id = _dataset_id(client, [["v"], ["1"], ["2"]])
    assert client.get("/api/datasets/nope/anomaly-configs").status_code == 404
    assert client.get(f"/api/datasets/{dataset_id}/anomaly-configs/nope").status_code == 404
    assert client.delete(f"/api/datasets/{dataset_id}/anomaly-configs/nope").status_code == 404


# ---------- IQR ----------


def test_iqr_flags_expected_outliers(client):
    values = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 100]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    assert _create_config(client, dataset_id, 0, "iqr", {"multiplier": 1.5}).status_code == 201

    response = _run(client, dataset_id)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["run"]["anomalies_found"] == 1
    anomaly = body["anomalies"][0]
    assert anomaly["row_number"] == 17  # data row index 16 -> row 17
    assert anomaly["original_value"] == "100"
    assert anomaly["method"] == "iqr"
    assert "upper IQR boundary" in anomaly["explanation"]
    assert anomaly["observed_value"] and anomaly["expected"]


def test_iqr_constant_column_skipped(client):
    dataset_id = _dataset_id(client, [["v"], *[["7"] for _ in range(10)]])
    assert _create_config(client, dataset_id, 0, "iqr", {}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 0
    assert body["notes"][0]["status"] == "skipped"
    assert "IQR" in body["notes"][0]["note"]


def test_iqr_small_dataset_skipped(client):
    dataset_id = _dataset_id(client, [["v"], *[[str(i)] for i in range(4)]])
    assert _create_config(client, dataset_id, 0, "iqr", {}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 0
    assert body["notes"][0]["status"] == "skipped"


# ---------- Z-score / modified Z ----------


def test_zscore_flags_outlier(client):
    values = [50, 51, 49, 50, 52, 48, 51, 50, 49, 51, 50, 200]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    assert _create_config(client, dataset_id, 0, "zscore", {"threshold": 2.0}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 1
    anomaly = body["anomalies"][0]
    assert anomaly["original_value"] == "200"
    assert "standard deviations" in anomaly["explanation"]


def test_zscore_zero_variance_skipped(client):
    dataset_id = _dataset_id(client, [["v"], *[["5"] for _ in range(8)]])
    assert _create_config(client, dataset_id, 0, "zscore", {}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 0
    assert body["notes"][0]["status"] == "skipped"
    assert "variance" in body["notes"][0]["note"]


def test_modified_zscore_flags_outlier(client):
    values = list(range(20, 40)) + [500]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    assert _create_config(client, dataset_id, 0, "modified_zscore", {"threshold": 3.0}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 1
    anomaly = body["anomalies"][0]
    assert anomaly["original_value"] == "500"
    assert "MAD" in anomaly["explanation"]


def test_modified_zscore_zero_mad_skipped(client):
    dataset_id = _dataset_id(client, [["v"], *[["3"] for _ in range(8)]])
    assert _create_config(client, dataset_id, 0, "modified_zscore", {}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 0
    assert "deviation" in body["notes"][0]["note"]


# ---------- frequency ----------


def test_frequency_flags_rare_categories(client):
    rows = [["cat"]]
    rows += [["common"]] * 40
    rows += [["rare1"], ["rare2"]]
    dataset_id = _dataset_id(client, rows)
    assert _create_config(
        client, dataset_id, 0, "frequency", {"max_count": 2, "max_percentage": 5.0, "min_rows": 20}
    ).status_code == 201
    body = _run(client, dataset_id).json()
    flagged = {item["original_value"] for item in body["anomalies"]}
    assert flagged == {"rare1", "rare2"}
    assert all("appears in only" in item["explanation"] for item in body["anomalies"])
    assert all("frequency" == item["method"] for item in body["anomalies"])


def test_frequency_skipped_below_min_rows(client):
    rows = [["cat"], ["a"], ["a"], ["b"], ["b"], ["b"], ["c"]]
    dataset_id = _dataset_id(client, rows)
    assert _create_config(
        client, dataset_id, 0, "frequency", {"max_count": 1, "max_percentage": 50.0, "min_rows": 20}
    ).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 0
    assert body["notes"][0]["status"] == "skipped"
    assert "evidence" in body["notes"][0]["note"]


# ---------- date anomalies ----------


def test_date_bounds_flag_out_of_range(client):
    rows = [["d"]]
    rows += [["2024-01-{:02d}".format(i)] for i in range(1, 29)]
    rows += [["1990-05-05"]]
    dataset_id = _dataset_id(client, rows)
    assert _create_config(
        client, dataset_id, 0, "date_anomaly", {"min_date": "2020-01-01", "max_date": "2024-12-31"}
    ).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 1
    anomaly = body["anomalies"][0]
    assert anomaly["original_value"] == "1990-05-05"
    assert "before the configured earliest bound" in anomaly["explanation"]


def test_date_distance_flags_distant_date(client):
    rows = [["d"]]
    rows += [["2024-01-{:02d}".format(i)] for i in range(1, 29)]
    rows += [["2030-06-15"]]
    dataset_id = _dataset_id(client, rows)
    assert _create_config(
        client, dataset_id, 0, "date_anomaly", {"max_distance_days": 100}
    ).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 1
    anomaly = body["anomalies"][0]
    assert anomaly["original_value"] == "2030-06-15"
    assert "days from the dataset median" in anomaly["explanation"]


def test_date_auto_distance_with_mad(client):
    rows = [["d"]]
    rows += [["2024-01-{:02d}".format(i)] for i in range(1, 29)]
    rows += [["2024-03-01"], ["2024-03-02"]]
    dataset_id = _dataset_id(client, rows)
    assert _create_config(client, dataset_id, 0, "date_anomaly", {}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] >= 1
    assert all(item["method"] == "date_anomaly" for item in body["anomalies"])


def test_date_small_no_config_skipped(client):
    rows = [["d"], ["2024-01-01"], ["2024-01-05"], ["2024-01-09"], ["2024-01-13"], ["2024-01-17"]]
    dataset_id = _dataset_id(client, rows)
    assert _create_config(client, dataset_id, 0, "date_anomaly", {}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 0
    assert body["notes"][0]["status"] == "skipped"


# ---------- runs, persistence, export, cascade ----------


def test_run_with_no_configs(client):
    dataset_id = _dataset_id(client, [["v"], ["1"], ["2"]])
    body = _run(client, dataset_id).json()
    assert body["run"]["configs_run"] == 0
    assert body["run"]["anomalies_found"] == 0


def test_disabled_config_not_run(client):
    values = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 100]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    config = _create_config(client, dataset_id, 0, "iqr", {}).json()
    client.patch(f"/api/datasets/{dataset_id}/anomaly-configs/{config['id']}", json={"enabled": False})
    body = _run(client, dataset_id).json()
    assert body["run"]["configs_run"] == 0
    assert body["run"]["anomalies_found"] == 0


def test_multiple_columns_and_methods(client):
    rows = [["num", "cat", "when"]]
    for i in range(29):
        rows.append([str(10 + i), "common", "2024-01-{:02d}".format((i % 28) + 1)])
    rows.append(["9999", "odd", "1990-01-01"])
    rows.append(["30", "odd", "2024-02-01"])
    dataset_id = _dataset_id(client, rows)
    assert _create_config(client, dataset_id, 0, "iqr", {}).status_code == 201
    assert _create_config(client, dataset_id, 1, "frequency", {"max_count": 2, "max_percentage": 10.0, "min_rows": 20}).status_code == 201
    assert _create_config(client, dataset_id, 2, "date_anomaly", {"min_date": "2020-01-01"}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["configs_run"] == 3
    assert body["run"]["columns_analyzed"] == 3
    methods = {item["method"] for item in body["anomalies"]}
    assert methods == {"iqr", "frequency", "date_anomaly"}


def test_missing_values_skipped(client):
    rows = [["v", "other"]]
    rows.append(["", "keep"])
    rows += [[str(v), "keep"] for v in range(10, 20)]
    rows.append(["100", "keep"])
    dataset_id = _dataset_id(client, rows)
    assert _create_config(client, dataset_id, 0, "iqr", {}).status_code == 201
    body = _run(client, dataset_id).json()
    assert body["run"]["anomalies_found"] == 1
    # "100" is data row index 11 -> row number 12
    assert body["anomalies"][0]["row_number"] == 12


def test_run_history_latest_and_detail_filters(client):
    values = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 100]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    assert _create_config(client, dataset_id, 0, "iqr", {}).status_code == 201
    first = _run(client, dataset_id).json()["run"]
    second = _run(client, dataset_id).json()["run"]

    runs = client.get(f"/api/datasets/{dataset_id}/anomaly-runs").json()["runs"]
    assert [run["id"] for run in runs] == [second["id"], first["id"]]

    latest = client.get(f"/api/datasets/{dataset_id}/anomaly-runs/latest").json()
    assert latest["run"]["id"] == second["id"]

    filtered = client.get(
        f"/api/datasets/{dataset_id}/anomaly-runs/latest",
        params={"method": "iqr", "search": "100"},
    ).json()
    assert filtered["anomalies_total"] == 1
    assert filtered["anomalies"][0]["original_value"] == "100"

    none = client.get(
        f"/api/datasets/{dataset_id}/anomaly-runs/latest",
        params={"method": "zscore"},
    ).json()
    assert none["anomalies_total"] == 0


def test_run_detail_invalid_ids(client):
    dataset_id = _dataset_id(client, [["v"], ["1"], ["2"]])
    assert client.get(f"/api/datasets/{dataset_id}/anomaly-runs/nope").status_code == 404
    assert client.get("/api/datasets/nope/anomaly-runs/latest").status_code == 404
    assert client.delete(f"/api/datasets/{dataset_id}/anomaly-runs/nope").status_code == 404


def test_delete_run_removes_results(client, db_session: Session):
    values = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 100]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    assert _create_config(client, dataset_id, 0, "iqr", {}).status_code == 201
    run_id = _run(client, dataset_id).json()["run"]["id"]

    assert client.delete(f"/api/datasets/{dataset_id}/anomaly-runs/{run_id}").status_code == 204
    assert client.get(f"/api/datasets/{dataset_id}/anomaly-runs/latest").status_code == 404
    assert db_session.query(AnomalyResult).filter(AnomalyResult.run_id == run_id).count() == 0
    assert db_session.query(AnomalyRun).filter(AnomalyRun.id == run_id).count() == 0


def test_persistence_across_restart(client, db_session: Session):
    values = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 100]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    assert _create_config(client, dataset_id, 0, "iqr", {"multiplier": 2.0}).status_code == 201
    run_id = _run(client, dataset_id).json()["run"]["id"]

    service = AnomalyService()
    run = service.get_run(db_session, dataset_id, run_id)
    assert run.anomalies_found == 1
    assert db_session.query(AnomalyConfig).filter(AnomalyConfig.dataset_id == dataset_id).count() == 1
    assert db_session.query(AnomalyResult).filter(AnomalyResult.run_id == run_id).count() == 1


def test_export_csv(client):
    values = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 100]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    assert _create_config(client, dataset_id, 0, "iqr", {}).status_code == 201
    run_id = _run(client, dataset_id).json()["run"]["id"]

    response = client.get(f"/api/datasets/{dataset_id}/anomaly-runs/{run_id}/export")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0] == [
        "dataset_id", "run_id", "column_name", "row_number", "original_value",
        "method", "observed_value", "expected", "explanation", "detected_at",
    ]
    assert len(rows) == 2
    assert rows[1][0] == dataset_id
    assert rows[1][1] == run_id
    assert rows[1][2] == "v"
    assert rows[1][4] == "100"
    assert rows[1][5] == "iqr"
    assert "IQR boundary" in rows[1][8]


def test_dataset_delete_cascades_anomaly_data(client, db_session: Session):
    values = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 100]
    dataset_id = _dataset_id(client, [["v"], *[[str(v)] for v in values]])
    assert _create_config(client, dataset_id, 0, "iqr", {}).status_code == 201
    run_id = _run(client, dataset_id).json()["run"]["id"]

    assert client.delete(f"/api/datasets/{dataset_id}").status_code == 204
    assert db_session.query(AnomalyConfig).filter(AnomalyConfig.dataset_id == dataset_id).count() == 0
    assert db_session.query(AnomalyRun).filter(AnomalyRun.dataset_id == dataset_id).count() == 0
    assert db_session.query(AnomalyResult).filter(AnomalyResult.dataset_id == dataset_id).count() == 0
    assert client.get(f"/api/datasets/{dataset_id}/anomaly-runs/{run_id}").status_code == 404
