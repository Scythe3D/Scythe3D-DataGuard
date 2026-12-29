from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class AnomalyConfig(Base):
    __tablename__ = "anomaly_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    column_index: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    params: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class AnomalyRun(Base):
    __tablename__ = "anomaly_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    configs_run: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    columns_analyzed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_evaluated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    anomalies_found: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    config_snapshot: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    started_at: Mapped[str] = mapped_column(String(64), nullable=False)
    finished_at: Mapped[str] = mapped_column(String(64), nullable=False)


class AnomalyResult(Base):
    __tablename__ = "anomaly_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    config_id: Mapped[str] = mapped_column(String(36), nullable=False)
    column_index: Mapped[int] = mapped_column(Integer, nullable=False)
    column_name: Mapped[str] = mapped_column(String(255), nullable=False)
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    original_value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    observed_value: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    expected: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    explanation: Mapped[str] = mapped_column(String(500), nullable=False)
    detected_at: Mapped[str] = mapped_column(String(64), nullable=False)
