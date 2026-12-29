from app.models.dataset import Dataset
from app.schemas.datasets import DatasetSummary


def dataset_summary(dataset: Dataset) -> DatasetSummary:
    return DatasetSummary(
        id=dataset.id,
        original_filename=dataset.original_filename,
        file_format=dataset.file_format,
        worksheet_name=dataset.worksheet_name,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        file_size_bytes=dataset.file_size_bytes,
        uploaded_at=dataset.uploaded_at,
        encoding=dataset.encoding,
        delimiter=dataset.delimiter,
    )
