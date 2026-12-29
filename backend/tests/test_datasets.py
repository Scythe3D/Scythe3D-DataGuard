from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.profiling import DatasetProfiler
from tests.helpers import csv_content, post_upload, xlsx_content


def test_csv_import_list_profile_column_and_delete(client):
    content = csv_content([["id", "name"], ["1", "Ada"], ["2", "Grace"], ["1", "Ada"]])
    response = post_upload(client, content, "people.csv")

    assert response.status_code == 201, response.text
    summary = response.json()
    assert summary["original_filename"] == "people.csv"
    assert summary["file_format"] == "csv"
    assert summary["row_count"] == 3
    assert summary["column_count"] == 2
    assert summary["encoding"] == "utf-8"
    assert summary["delimiter"] == ","
    dataset_id = summary["id"]

    listed = client.get("/api/datasets")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["datasets"]] == [dataset_id]

    profile = client.get(f"/api/datasets/{dataset_id}/profile")
    assert profile.status_code == 200
    profile_data = profile.json()
    assert profile_data["overview"]["row_count"] == 3
    assert profile_data["overview"]["duplicate_row_count"] == 1
    assert profile_data["columns"][0]["inferred_type"] == "integer"
    assert profile_data["columns"][1]["inferred_type"] == "text"

    column = client.get(f"/api/datasets/{dataset_id}/columns/1")
    assert column.status_code == 200
    assert column.json()["name"] == "name"
    assert column.json()["text_stats"]["top_values"][0]["value"] == "Ada"

    assert client.delete(f"/api/datasets/{dataset_id}").status_code == 204
    assert client.get(f"/api/datasets/{dataset_id}/profile").status_code == 404
    assert client.get("/api/datasets").json()["datasets"] == []


def test_xlsx_single_sheet_import(client):
    content = xlsx_content({"Customers": [["id", "name"], ["1", "Ada"], ["2", "Grace"]]})
    response = post_upload(client, content, "customers.xlsx")

    assert response.status_code == 201, response.text
    summary = response.json()
    assert summary["file_format"] == "xlsx"
    assert summary["worksheet_name"] == "Customers"
    assert summary["row_count"] == 2
    assert summary["column_count"] == 2


def test_xlsx_multiple_sheets_requires_selection_then_imports(client):
    content = xlsx_content(
        {
            "First": [["value"], ["one"]],
            "Second": [["value"], ["two"], ["three"]],
        }
    )

    required = post_upload(client, content, "multi.xlsx")
    assert required.status_code == 422
    detail = required.json()["detail"]
    assert detail["code"] == "worksheet_selection_required"
    assert detail["sheets"] == ["First", "Second"]

    selected = post_upload(client, content, "multi.xlsx", sheet_name="Second")
    assert selected.status_code == 201, selected.text
    summary = selected.json()
    assert summary["worksheet_name"] == "Second"
    assert summary["row_count"] == 2


def test_unsupported_empty_and_malformed_files(client):
    unsupported = post_upload(client, b"name\nAda\n", "data.txt")
    assert unsupported.status_code == 400
    assert "Unsupported file type" in unsupported.json()["detail"]

    empty = post_upload(client, b"", "empty.csv")
    assert empty.status_code == 400

    malformed = post_upload(client, b"a,b\n1,2,3\n", "malformed.csv")
    assert malformed.status_code == 400
    assert "Could not parse CSV" in malformed.json()["detail"]

    corrupt_xlsx = post_upload(client, b"not a workbook", "corrupt.xlsx")
    assert corrupt_xlsx.status_code == 400


def test_semicolon_and_non_utf8_csv(client):
    content = "name;city\nJosé;Zürich\nAna;Bern\n".encode("cp1252")
    response = post_upload(client, content, "semicolon.csv")

    assert response.status_code == 201, response.text
    summary = response.json()
    assert summary["delimiter"] == ";"
    assert summary["encoding"] == "cp1252"

    profile = client.get(f"/api/datasets/{summary['id']}/profile")
    names = [column["name"] for column in profile.json()["columns"]]
    assert names == ["name", "city"]


def test_duplicate_column_names_are_preserved(client):
    content = csv_content([["a", "a", "b"], ["1", "2", "x"], ["3", "4", "y"]])
    response = post_upload(client, content, "duplicates.csv")

    assert response.status_code == 201, response.text
    dataset_id = response.json()["id"]
    profile = client.get(f"/api/datasets/{dataset_id}/profile")
    assert [column["name"] for column in profile.json()["columns"]] == ["a", "a", "b"]

    second = client.get(f"/api/datasets/{dataset_id}/columns/1")
    assert second.status_code == 200
    assert second.json()["column_index"] == 1


def test_row_limit_is_enforced(client):
    rows = [["id"]] + [[str(index)] for index in range(51)]
    response = post_upload(client, csv_content(rows), "too-many.csv")

    assert response.status_code == 400
    assert "maximum of 50 rows" in response.json()["detail"]


def test_upload_size_limit_is_enforced():
    app = create_app()
    settings = get_settings()
    limited = Settings(
        database_url=settings.database_url,
        data_directory=settings.data_directory,
        max_upload_size_bytes=20,
        max_dataset_rows=settings.max_dataset_rows,
        profile_top_values=settings.profile_top_values,
    )
    app.dependency_overrides[get_settings] = lambda: limited
    from fastapi.testclient import TestClient

    test_client = TestClient(app)
    try:
        registered = test_client.post(
            "/api/auth/register",
            json={"username": f"size-{uuid4().hex[:12]}", "password": "test-password-123"},
        )
        assert registered.status_code == 201
        response = post_upload(test_client, b"id,name,city\n1,Ada,Paris\n2,Grace,Berlin\n", "large.csv")
        assert response.status_code == 413
        assert "maximum upload size" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_dataset_metadata_and_file_survive_new_database_session(client):
    response = post_upload(client, csv_content([["id"], ["1"], ["2"]]), "persist.csv")
    assert response.status_code == 201
    dataset_id = response.json()["id"]

    settings = get_settings()
    engine = create_engine(settings.database_url)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        profiler = DatasetProfiler(settings)
        profile = profiler.profile(db, dataset_id)
        assert profile.overview.row_count == 2
        assert profile.columns[0].inferred_type == "integer"
    finally:
        db.close()
        engine.dispose()


def test_invalid_dataset_and_column_identifiers(client):
    response = post_upload(client, csv_content([["id"], ["1"]]), "one.csv")
    dataset_id = response.json()["id"]

    assert client.get("/api/datasets/not-a-dataset").status_code == 404
    assert client.get("/api/datasets/not-a-dataset/profile").status_code == 404
    assert client.get(f"/api/datasets/{dataset_id}/columns/99").status_code == 404
    assert client.delete("/api/datasets/not-a-dataset").status_code == 404
