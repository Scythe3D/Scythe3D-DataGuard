from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import csv_content, post_upload


def _register(client: TestClient, username: str | None = None, password: str = "test-password-123") -> TestClient:
    client = TestClient(create_app())
    name = username or f"user-{uuid4().hex[:12]}"
    response = client.post("/api/auth/register", json={"username": name, "password": password})
    assert response.status_code == 201, response.text
    return client


def test_register_login_me_logout_flow():
    client = TestClient(create_app())
    username = f"flow-{uuid4().hex[:12]}"

    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/datasets").status_code == 401

    registered = client.post("/api/auth/register", json={"username": username, "password": "test-password-123"})
    assert registered.status_code == 201
    assert registered.json()["username"] == username
    assert "dg_session" in registered.headers.get("set-cookie", "")

    assert client.get("/api/auth/me").json()["username"] == username

    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401

    logged_in = TestClient(create_app())
    login = logged_in.post("/api/auth/login", json={"username": username, "password": "test-password-123"})
    assert login.status_code == 200
    assert logged_in.get("/api/auth/me").json()["username"] == username


def test_login_rejects_bad_credentials():
    client = TestClient(create_app())
    username = f"bad-{uuid4().hex[:12]}"
    client.post("/api/auth/register", json={"username": username, "password": "test-password-123"})

    fresh = TestClient(create_app())
    wrong_password = fresh.post("/api/auth/login", json={"username": username, "password": "wrong-password"})
    assert wrong_password.status_code == 401
    missing_user = fresh.post("/api/auth/login", json={"username": "nobody", "password": "test-password-123"})
    assert missing_user.status_code == 401


def test_register_rejects_duplicate_username_and_weak_password():
    client = TestClient(create_app())
    username = f"dup-{uuid4().hex[:12]}"
    client.post("/api/auth/register", json={"username": username, "password": "test-password-123"})

    other = TestClient(create_app())
    duplicate = other.post("/api/auth/register", json={"username": username, "password": "test-password-123"})
    assert duplicate.status_code == 409

    weak = client.post("/api/auth/register", json={"username": f"weak-{uuid4().hex[:8]}", "password": "short"})
    assert weak.status_code == 422


def test_demo_creates_isolated_guest_workspace():
    client = TestClient(create_app())
    response = client.post("/api/auth/demo")
    assert response.status_code == 201
    assert response.json()["is_guest"] is True
    assert client.get("/api/datasets").json()["datasets"] == []


def test_users_cannot_access_each_others_datasets():
    owner = _register(TestClient(create_app()))
    intruder = _register(TestClient(create_app()))

    upload = post_upload(owner, csv_content([["id", "name"], ["1", "Ada"]]), "private.csv")
    assert upload.status_code == 201
    dataset_id = upload.json()["id"]

    assert [d["id"] for d in owner.get("/api/datasets").json()["datasets"]] == [dataset_id]
    assert intruder.get("/api/datasets").json()["datasets"] == []

    for path in (
        f"/api/datasets/{dataset_id}",
        f"/api/datasets/{dataset_id}/profile",
        f"/api/datasets/{dataset_id}/columns/0",
        f"/api/datasets/{dataset_id}/report",
        f"/api/datasets/{dataset_id}/rules",
        f"/api/datasets/{dataset_id}/validations",
        f"/api/datasets/{dataset_id}/anomaly-configs",
        f"/api/datasets/{dataset_id}/anomaly-runs",
        f"/api/datasets/{dataset_id}/anomaly-methods",
    ):
        assert intruder.get(path).status_code == 404, path

    assert intruder.delete(f"/api/datasets/{dataset_id}").status_code == 404
    assert owner.get(f"/api/datasets/{dataset_id}/profile").status_code == 200
