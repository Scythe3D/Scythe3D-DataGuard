"""Tests for storage quotas, rate limits, observability, and ML scoring."""

import os
import time
from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest

from app.core.config import Settings, get_settings
from app.core import metrics, ratelimit
from app.database.session import SessionLocal
from app.models.dataset import Dataset
from app.services.datasets import DatasetService
from app.services.errors import StorageQuotaError
from app.services.ml_anomalies import MLAnomalyError, score_dataset
from app.services.maintenance import cleanup_tmp_files, cleanup_orphaned_files, cleanup_old_results
from app.models.validation import ValidationRun
from tests.helpers import csv_content


def _settings(**overrides) -> Settings:
    base = dict(
        database_url=f"sqlite:///{Path(os.environ['DATAGUARD_DATABASE_URL'].replace('sqlite:///', '')).as_posix()}",
        data_directory=os.environ["DATAGUARD_DATA_DIRECTORY"],
    )
    base.update(overrides)
    return Settings(**base)


def _import(service, db, owner_id, name="d.csv"):
    tmp_dir = Path(service.tmp_directory)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    content = csv_content([["a", "b"], ["1", "x"], ["2", "y"]])
    temp = tmp_dir / f"{uuid4().hex}.csv"
    temp.write_bytes(content)
    try:
        return service.import_dataset(db, temp_path=temp, original_filename=name, owner_id=owner_id)
    finally:
        temp.unlink(missing_ok=True)


class TestQuotas:
    def test_dataset_count_quota(self, db_session):
        settings = _settings(max_datasets_per_user=1)
        service = DatasetService(settings)
        owner = f"u-{uuid4().hex[:8]}"
        _import(service, db_session, owner)
        with pytest.raises(StorageQuotaError, match="Dataset limit"):
            _import(service, db_session, owner, "d2.csv")

    def test_storage_byte_quota(self, db_session):
        settings = _settings(max_datasets_per_user=0, max_user_storage_bytes=10)
        service = DatasetService(settings)
        owner = f"u-{uuid4().hex[:8]}"
        # first upload itself exceeds the tiny quota
        with pytest.raises(StorageQuotaError, match="Storage quota"):
            _import(service, db_session, owner)

    def test_quota_is_per_user(self, db_session):
        settings = _settings(max_datasets_per_user=1)
        service = DatasetService(settings)
        _import(service, db_session, "user-a")
        _import(service, db_session, "user-b")  # different user unaffected
        assert db_session.query(Dataset).count() == 2


class TestRateLimit:
    def test_upload_rate_limit_returns_429(self, client, monkeypatch):
        monkeypatch.setenv("DATAGUARD_UPLOAD_RATE_LIMIT_PER_HOUR", "2")
        get_settings.cache_clear()
        try:
            content = csv_content([["a"], ["1"]])
            codes = [
                client.post("/api/datasets", files={"file": ("d.csv", content, "text/csv")}).status_code
                for _ in range(3)
            ]
            assert codes[:2] == [201, 201]
            assert codes[2] == 429
        finally:
            monkeypatch.delenv("DATAGUARD_UPLOAD_RATE_LIMIT_PER_HOUR", raising=False)
            get_settings.cache_clear()

    def test_limiter_window(self):
        lim = ratelimit.SlidingWindowRateLimiter()
        assert lim.retry_after("k", 2, 60) is None
        assert lim.retry_after("k", 2, 60) is None
        retry = lim.retry_after("k", 2, 60)
        assert retry is not None and retry > 0
        assert lim.retry_after("other", 2, 60) is None


class TestObservability:
    def test_health_includes_uptime_and_storage(self, client):
        response = client.get("/api/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["uptime_seconds"] >= 0
        assert body["data_bytes"] >= 0

    def test_deep_health(self, client):
        response = client.get("/api/health/deep")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["checks"]["database"] == "ok"

    def test_metrics_prometheus_format(self, client):
        client.get("/api/health")
        response = client.get("/api/metrics")
        assert response.status_code == 200
        assert "dataguard_uptime_seconds" in response.text
        assert "http_requests_total" in response.text

    def test_security_headers(self, client):
        response = client.get("/api/health")
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"

    def test_metrics_recorded(self, client):
        metrics.reset()
        client.get("/api/health")
        text = metrics.render_prometheus()
        # starlette >=1.x reports route.path without the include_router prefix
        assert 'route="/health"' in text or 'route="/api/health"' in text


class TestMaintenance:
    def test_tmp_cleanup_removes_stale_files(self):
        settings = _settings(tmp_max_age_hours=1)
        tmp = Path(settings.data_directory) / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        stale = tmp / "stale.csv"
        stale.write_bytes(b"old")
        old = time.time() - 7200
        os.utime(stale, (old, old))
        fresh = tmp / "fresh.csv"
        fresh.write_bytes(b"new")
        result = cleanup_tmp_files(settings)
        assert result["tmp_files_removed"] == 1
        assert not stale.exists() and fresh.exists()

    def test_orphaned_file_cleanup(self, db_session):
        settings = _settings()
        files = Path(settings.data_directory) / "files"
        files.mkdir(parents=True, exist_ok=True)
        orphan = files / "orphan.csv"
        orphan.write_bytes(b"x")
        # referenced file must survive
        keep = files / "keep.csv"
        keep.write_bytes(b"y")
        db_session.add(Dataset(
            id=str(uuid4()), owner_id="u", original_filename="k.csv",
            stored_filename="keep.csv", file_format="csv", row_count=1,
            column_count=1, file_size_bytes=1, column_names="[]",
            uploaded_at="2024-01-01T00:00:00+00:00",
        ))
        db_session.commit()
        result = cleanup_orphaned_files(settings, db_session)
        assert result["orphaned_files_removed"] == 1
        assert not orphan.exists() and keep.exists()

    def test_retention_deletes_old_runs_keeps_recent(self, db_session):
        settings = _settings(results_retention_days=30)
        old = ValidationRun(id=str(uuid4()), dataset_id="d", rules_total=0,
                            started_at="2020-01-01T00:00:00+00:00", finished_at="2020-01-01T00:00:00+00:00")
        recent = ValidationRun(id=str(uuid4()), dataset_id="d", rules_total=0,
                               started_at="2999-01-01T00:00:00+00:00", finished_at="2999-01-01T00:00:00+00:00")
        db_session.add_all([old, recent])
        db_session.commit()
        old_id, recent_id = old.id, recent.id
        result = cleanup_old_results(settings, db_session)
        assert result["validation_runs_removed"] == 1
        db_session.expire_all()
        remaining = {r.id for r in db_session.query(ValidationRun).all()}
        assert recent_id in remaining and old_id not in remaining

    def test_retention_disabled(self, db_session):
        settings = _settings(results_retention_days=0)
        result = cleanup_old_results(settings, db_session)
        assert result["retention_disabled"] is True


class TestMLScoring:
    def _frame(self, n=60, outliers=True):
        base = pd.DataFrame({
            "x": list(range(n)),
            "y": [v * 2 + 1 for v in range(n)],
        })
        if outliers:
            base.loc[0, "x"] = 1e6
            base.loc[1, "y"] = -1e6
        return base

    def test_scores_outliers_highest(self):
        result = score_dataset(self._frame(), n_estimators=50, top_k=5)
        top = result["top_anomalies"]
        assert top
        flagged = {row["row_index"] for row in top[:2]}
        assert flagged == {0, 1}
        assert result["rows_scored"] == 60
        assert result["method"] == "isolation_forest"

    def test_insufficient_rows_raises(self):
        with pytest.raises(MLAnomalyError, match="at least"):
            score_dataset(pd.DataFrame({"x": [1, 2, 3]}))

    def test_no_numeric_columns_raises(self):
        frame = pd.DataFrame({"name": [f"r{i}" for i in range(30)]})
        with pytest.raises(MLAnomalyError, match="numeric"):
            score_dataset(frame)

    def test_deterministic(self):
        frame = self._frame()
        a = score_dataset(frame, n_estimators=30, top_k=3)
        b = score_dataset(frame, n_estimators=30, top_k=3)
        assert [r["row_index"] for r in a["top_anomalies"]] == [r["row_index"] for r in b["top_anomalies"]]

    def test_missing_values_imputed_and_counted(self):
        frame = self._frame()
        frame.loc[5, "x"] = None
        result = score_dataset(frame, n_estimators=30, top_k=3)
        assert result["imputed_cells"] >= 1

    def test_ml_scan_endpoint(self, client):
        # conftest caps datasets at 50 rows; stay under it
        rows = [["x", "y"]] + [[i, i * 2] for i in range(45)]
        rows[1] = [10**7, -10**7]
        csv = "\n".join(",".join(map(str, r)) for r in rows).encode()
        up = client.post("/api/datasets", files={"file": ("ml.csv", csv, "text/csv")})
        assert up.status_code == 201, up.text
        dataset_id = up.json()["id"]
        response = client.post(f"/api/datasets/{dataset_id}/ml-scan", json={"n_estimators": 30, "top_k": 5})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["method"] == "isolation_forest"
        assert body["top_anomalies"][0]["row_index"] == 0

    def test_ml_scan_requires_auth(self, client):
        # second client without session
        from fastapi.testclient import TestClient
        from app.main import create_app

        anon = TestClient(create_app())
        up = anon.post("/api/datasets", files={"file": ("x.csv", b"a\n1\n", "text/csv")})
        assert up.status_code == 401
