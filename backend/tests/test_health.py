from fastapi.testclient import TestClient

from app.main import create_app


def test_health_endpoint() -> None:
    client = TestClient(create_app())
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "DataGuard API"
    assert body["version"] == "0.1.0"
    assert body["database"] == "sqlite"
    assert body["uptime_seconds"] >= 0
    assert body["data_bytes"] >= 0
    assert "x-request-id" in response.headers
