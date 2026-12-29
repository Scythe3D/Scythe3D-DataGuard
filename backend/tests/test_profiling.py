import math

from tests.helpers import csv_content, post_upload


def _profile(client, content: bytes, filename: str = "profile.csv") -> dict:
    response = post_upload(client, content, filename)
    assert response.status_code == 201, response.text
    dataset_id = response.json()["id"]
    profile = client.get(f"/api/datasets/{dataset_id}/profile")
    assert profile.status_code == 200, profile.text
    return profile.json()


def test_dataset_overview_and_duplicate_rows(client):
    rows = [
        ["id", "name", "score", "joined", "mixed", "notes"],
        ["1", "Ada", "10", "2024-01-01", "1", "alpha"],
        ["2", "Grace", "20", "2024-01-03", "2", "beta"],
        ["3", "Ada", "30", "2024-01-02", "abc", "alpha"],
        ["1", "Ada", "10", "2024-01-01", "1", "alpha"],
        ["2", "Grace", "20", "2024-01-03", "2024-01-01", " "],
    ]
    # Make the last row share the duplicated first row except for the notes cell.
    rows[4][5] = "alpha"
    rows[5][3] = "not-a-date"
    rows[5][4] = ""
    rows[5][5] = " "

    profile = _profile(client, csv_content(rows))
    overview = profile["overview"]

    assert overview["row_count"] == 5
    assert overview["column_count"] == 6
    assert overview["duplicate_row_count"] == 1
    assert overview["missing_cell_count"] == 2
    assert overview["memory_usage_bytes"] > 0
    assert math.isclose(overview["completeness_percentage"], 93.333333, rel_tol=1e-4)
    assert {item["inferred_type"]: item["count"] for item in overview["type_distribution"]} == {
        "date": 1,
        "integer": 2,
        "mixed": 1,
        "text": 2,
    }


def test_numeric_column_statistics(client):
    rows = [["score"], ["10"], ["20"], ["30"], ["10"], ["20"]]
    profile = _profile(client, csv_content(rows))
    column = profile["columns"][0]

    assert column["inferred_type"] == "integer"
    assert column["non_null_count"] == 5
    assert column["unique_count"] == 3
    assert column["duplicate_value_count"] == 2
    stats = column["numeric_stats"]
    assert stats["minimum"] == 10
    assert stats["maximum"] == 30
    assert stats["mean"] == 18
    assert stats["median"] == 20
    assert math.isclose(stats["stddev"], math.sqrt(70), rel_tol=1e-6)
    assert stats["q1"] == 10
    assert stats["q2"] == 20
    assert stats["q3"] == 20


def test_text_column_statistics_and_whitespace(client):
    rows = [
        ["name", "id"],
        ["alpha", "1"],
        ["beta", "2"],
        ["alpha", "3"],
        [" ", "4"],
        ["", "5"],
    ]
    profile = _profile(client, csv_content(rows))
    column = profile["columns"][0]

    assert column["inferred_type"] == "text"
    assert column["non_null_count"] == 3
    assert column["missing_count"] == 2
    assert column["empty_value_count"] == 1
    assert column["whitespace_only_count"] == 1
    assert column["unique_count"] == 2
    assert column["duplicate_value_count"] == 1
    top = column["text_stats"]["top_values"][0]
    assert top["value"] == "alpha"
    assert top["count"] == 2
    assert math.isclose(top["percentage"], 66.666666, rel_tol=1e-4)


def test_date_column_statistics_and_invalid_values(client):
    rows = [["joined"], ["2024-01-01"], ["2024-01-03"], ["2024-01-02"], ["2024-01-01"], ["not-a-date"]]
    profile = _profile(client, csv_content(rows))
    column = profile["columns"][0]

    assert column["inferred_type"] == "date"
    assert column["date_stats"]["earliest"] == "2024-01-01T00:00:00"
    assert column["date_stats"]["latest"] == "2024-01-03T00:00:00"
    assert column["date_stats"]["invalid_date_count"] == 1


def test_datetime_column_is_detected(client):
    rows = [["created"], ["2024-01-01T10:30:00"], ["2024-01-02 11:45:00"], ["2024-01-03 09:00:00"]]
    profile = _profile(client, csv_content(rows))
    column = profile["columns"][0]

    assert column["inferred_type"] == "datetime"
    assert column["date_stats"]["earliest"] == "2024-01-01T10:30:00"
    assert column["date_stats"]["latest"] == "2024-01-03T09:00:00"


def test_mixed_column_does_not_receive_type_specific_stats(client):
    rows = [["mixed"], ["1"], ["2"], ["abc"], ["2024-01-01"], [""]]
    profile = _profile(client, csv_content(rows))
    column = profile["columns"][0]

    assert column["inferred_type"] == "mixed"
    assert column["numeric_stats"] is None
    assert column["date_stats"] is None
    assert column["text_stats"] is not None
    assert column["text_stats"]["distinct_count"] == column["unique_count"]


def test_column_profile_endpoint_matches_profile_column(client):
    rows = [["id", "label"], ["1", "x"], ["2", "y"]]
    profile = _profile(client, csv_content(rows))
    dataset_id = profile["dataset"]["id"]

    response = client.get(f"/api/datasets/{dataset_id}/columns/0")
    assert response.status_code == 200
    assert response.json() == profile["columns"][0]
