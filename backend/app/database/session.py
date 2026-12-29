from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.database.base import Base
from app.models import anomaly, dataset, health, user, validation  # noqa: F401

settings = get_settings()
DATABASE_URL = settings.database_url


def _database_path() -> Path | None:
    if not DATABASE_URL.startswith("sqlite:///"):
        return None
    raw_path = DATABASE_URL.removeprefix("sqlite:///")
    return Path(raw_path)


def ensure_database_directory() -> None:
    database_path = _database_path()
    if database_path is not None and str(database_path) not in {"", ":memory:"}:
        database_path.parent.mkdir(parents=True, exist_ok=True)


ensure_database_directory()
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _ensure_owner_column() -> None:
    inspector = inspect(engine)
    if "datasets" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("datasets")}
    if "owner_id" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE datasets ADD COLUMN owner_id VARCHAR(36)"))
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_datasets_owner_id ON datasets (owner_id)"))


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _ensure_owner_column()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
