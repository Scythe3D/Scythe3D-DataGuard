"""Per-user and global storage quotas for uploaded datasets."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.dataset import Dataset
from app.services.errors import StorageQuotaError

logger = logging.getLogger(__name__)


def user_dataset_count(db: Session, owner_id: str | None) -> int:
    query = db.query(func.count(Dataset.id))
    if owner_id is not None:
        query = query.filter(Dataset.owner_id == owner_id)
    return int(query.scalar() or 0)


def user_storage_bytes(db: Session, owner_id: str | None) -> int:
    query = db.query(func.coalesce(func.sum(Dataset.file_size_bytes), 0))
    if owner_id is not None:
        query = query.filter(Dataset.owner_id == owner_id)
    return int(query.scalar() or 0)


def check_upload_quota(
    db: Session,
    settings: Settings,
    owner_id: str | None,
    incoming_bytes: int,
) -> None:
    """Raise StorageQuotaError when a new upload would exceed limits."""
    if owner_id is None:
        return
    max_datasets = settings.max_datasets_per_user
    if max_datasets > 0 and user_dataset_count(db, owner_id) >= max_datasets:
        raise StorageQuotaError(
            f"Dataset limit reached ({max_datasets}). Delete a dataset before uploading another."
        )
    max_bytes = settings.max_user_storage_bytes
    if max_bytes > 0:
        used = user_storage_bytes(db, owner_id)
        if used + incoming_bytes > max_bytes:
            raise StorageQuotaError(
                f"Storage quota exceeded: {used:,} of {max_bytes:,} bytes used. "
                "Delete datasets before uploading more."
            )
    logger.debug("quota check ok user=%s incoming=%d", owner_id, incoming_bytes)


def directory_size(path: Path) -> int:
    total = 0
    try:
        for entry in path.rglob("*"):
            if entry.is_file() and not entry.is_symlink():
                try:
                    total += entry.stat().st_size
                except OSError:
                    continue
    except OSError:
        pass
    return total
