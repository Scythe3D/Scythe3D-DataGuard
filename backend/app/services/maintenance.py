"""Safe cleanup and retention jobs.

Everything here is idempotent, logs each deletion, and supports dry-run.
User-owned datasets are never deleted; retention only applies to generated
validation/anomaly result rows and stale temporary/orphaned files.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.database.session import SessionLocal
from app.models.anomaly import AnomalyResult, AnomalyRun
from app.models.dataset import Dataset
from app.models.validation import ValidationFailure, ValidationRun
from app.services.quotas import directory_size

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def cleanup_tmp_files(settings: Settings, *, max_age_hours: float | None = None, dry_run: bool = False) -> dict:
    """Delete abandoned temp uploads older than the configured age."""
    tmp_dir = Path(settings.data_directory) / "tmp"
    max_age = max_age_hours if max_age_hours is not None else settings.tmp_max_age_hours
    cutoff = time.time() - max_age * 3600
    removed = []
    if tmp_dir.is_dir():
        for entry in tmp_dir.iterdir():
            if not entry.is_file():
                continue
            try:
                if entry.stat().st_mtime < cutoff:
                    removed.append(entry.name)
                    if not dry_run:
                        entry.unlink(missing_ok=True)
            except OSError:
                continue
    for name in removed:
        logger.info("cleanup tmp file %s%s", name, " (dry-run)" if dry_run else "")
    return {"tmp_files_removed": len(removed), "names": removed[:50]}


def cleanup_orphaned_files(settings: Settings, db: Session, *, dry_run: bool = False) -> dict:
    """Delete files in data/files not referenced by any Dataset row."""
    files_dir = Path(settings.data_directory) / "files"
    referenced = {row.stored_filename for row in db.query(Dataset.stored_filename).all()}
    removed = []
    if files_dir.is_dir():
        for entry in files_dir.iterdir():
            if entry.is_file() and entry.name not in referenced:
                removed.append(entry.name)
                if not dry_run:
                    entry.unlink(missing_ok=True)
    for name in removed:
        logger.info("cleanup orphaned dataset file %s%s", name, " (dry-run)" if dry_run else "")
    return {"orphaned_files_removed": len(removed), "names": removed[:50]}


def cleanup_old_results(settings: Settings, db: Session, *, retention_days: int | None = None, dry_run: bool = False) -> dict:
    """Delete validation/anomaly run details older than the retention window.

    Run summary rows and their detail rows are removed together once the run
    itself is older than ``results_retention_days``. A value of 0 disables
    retention. Datasets, rules, and configs are never touched.
    """
    days = settings.results_retention_days if retention_days is None else retention_days
    if days <= 0:
        return {"retention_disabled": True}
    cutoff_dt = _utcnow() - timedelta(days=days)
    cutoff = cutoff_dt.isoformat()

    def _old_ids(model) -> list[str]:
        out = []
        for row in db.query(model.id, model.started_at).filter(model.started_at < cutoff):
            parsed = _parse_ts(row.started_at)
            if parsed is not None and parsed < cutoff_dt:
                out.append(row.id)
        return out

    validation_ids = _old_ids(ValidationRun)
    anomaly_ids = _old_ids(AnomalyRun)

    failures = anomalies = 0
    if validation_ids and not dry_run:
        failures = db.execute(
            delete(ValidationFailure).where(ValidationFailure.run_id.in_(validation_ids))
        ).rowcount or 0
        db.execute(delete(ValidationRun).where(ValidationRun.id.in_(validation_ids)))
    if anomaly_ids and not dry_run:
        anomalies = db.execute(
            delete(AnomalyResult).where(AnomalyResult.run_id.in_(anomaly_ids))
        ).rowcount or 0
        db.execute(delete(AnomalyRun).where(AnomalyRun.id.in_(anomaly_ids)))
    if not dry_run:
        db.commit()
    for rid in validation_ids[:50]:
        logger.info("retention: deleted validation run %s%s", rid, " (dry-run)" if dry_run else "")
    for rid in anomaly_ids[:50]:
        logger.info("retention: deleted anomaly run %s%s", rid, " (dry-run)" if dry_run else "")
    return {
        "validation_runs_removed": len(validation_ids),
        "anomaly_runs_removed": len(anomaly_ids),
        "validation_failures_removed": failures,
        "anomaly_results_removed": anomalies,
        "retention_days": days,
    }


def storage_report(settings: Settings, db: Session) -> dict:
    data_dir = Path(settings.data_directory)
    return {
        "data_directory": str(data_dir),
        "data_bytes": directory_size(data_dir),
        "tmp_bytes": directory_size(data_dir / "tmp"),
        "files_bytes": directory_size(data_dir / "files"),
        "datasets": int(db.query(Dataset).count()),
    }


def run_cleanup(settings: Settings | None = None, *, dry_run: bool = False) -> dict:
    """Full cleanup pass; used by the maintenance CLI and tests."""
    settings = settings or Settings()
    db = SessionLocal()
    try:
        report = {
            "dry_run": dry_run,
            "tmp": cleanup_tmp_files(settings, dry_run=dry_run),
            "results": cleanup_old_results(settings, db, dry_run=dry_run),
            "orphans": cleanup_orphaned_files(settings, db, dry_run=dry_run),
            "storage": storage_report(settings, db),
        }
    finally:
        db.close()
    logger.info("maintenance cleanup complete: %s", report)
    return report
