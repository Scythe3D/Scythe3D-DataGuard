from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DATAGUARD_", env_file=".env", extra="ignore")

    app_name: str = "DataGuard API"
    app_version: str = "0.1.0"
    database_url: str = f"sqlite:///{(BACKEND_ROOT / 'dataguard.db').as_posix()}"
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    log_level: str = "INFO"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    data_directory: Path = BACKEND_ROOT / "data"
    frontend_dist: Path = BACKEND_ROOT.parent / "frontend" / "dist"
    max_upload_size_bytes: int = 50 * 1024 * 1024
    max_dataset_rows: int = 100_000
    profile_top_values: int = 10
    cookie_secure: bool = False
    session_ttl_days: int = 30

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
