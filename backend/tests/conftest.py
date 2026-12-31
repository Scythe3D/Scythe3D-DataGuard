import os
import tempfile
from pathlib import Path
from uuid import uuid4

_TEST_ROOT = Path(tempfile.mkdtemp(prefix="dataguard-test-"))
os.environ.setdefault("DATAGUARD_DATABASE_URL", f"sqlite:///{(_TEST_ROOT / 'test.db').as_posix()}")
os.environ.setdefault("DATAGUARD_DATA_DIRECTORY", str(_TEST_ROOT / "data"))
os.environ.setdefault("DATAGUARD_MAX_DATASET_ROWS", "50")
os.environ.setdefault("DATAGUARD_MAX_UPLOAD_SIZE_BYTES", str(5 * 1024 * 1024))
os.environ.setdefault("DATAGUARD_PROFILE_TOP_VALUES", "5")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.main import create_app
from app.models import (
    AnomalyConfig,
    AnomalyResult,
    AnomalyRun,
    AuthSession,
    Dataset,
    HealthCheck,
    User,
    ValidationFailure,
    ValidationRule,
    ValidationRun,
)



@pytest.fixture(autouse=True)
def clean_state():
    db = SessionLocal()
    try:
        db.query(AnomalyResult).delete()
        db.query(AnomalyRun).delete()
        db.query(AnomalyConfig).delete()
        db.query(ValidationFailure).delete()
        db.query(ValidationRun).delete()
        db.query(ValidationRule).delete()
        db.query(Dataset).delete()
        db.query(HealthCheck).delete()
        db.query(AuthSession).delete()
        db.query(User).delete()
        db.commit()
    finally:
        db.close()

    settings = get_settings()
    for directory in (Path(settings.data_directory) / "files", Path(settings.data_directory) / "tmp"):
        if directory.exists():
            for path in directory.iterdir():
                if path.is_file():
                    path.unlink()
    from app.core import metrics, ratelimit

    ratelimit.limiter.reset()
    metrics.reset()
    yield


@pytest.fixture
def db_session() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def client() -> TestClient:
    test_client = TestClient(create_app())
    username = f"user-{uuid4().hex[:12]}"
    response = test_client.post(
        "/api/auth/register", json={"username": username, "password": "test-password-123"}
    )
    assert response.status_code == 201, response.text
    return test_client
