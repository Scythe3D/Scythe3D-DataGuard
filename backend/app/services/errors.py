class DatasetServiceError(Exception):
    """Base class for dataset service failures."""


class DatasetValidationError(DatasetServiceError):
    """The supplied file or request cannot be processed."""


class DatasetNotFoundError(DatasetServiceError):
    """The requested dataset or column does not exist."""


class DatasetFileError(DatasetServiceError):
    """A stored dataset file is unavailable or unreadable."""


class EmptyUploadError(DatasetValidationError):
    """The uploaded file contains no data."""


class UploadTooLargeError(DatasetValidationError):
    """The uploaded file exceeds the configured size limit."""


class StorageQuotaError(DatasetServiceError):
    """The user has reached a storage or dataset-count quota."""


class WorksheetSelectionRequired(DatasetValidationError):
    def __init__(self, sheets: list[str]):
        self.sheets = sheets
        super().__init__("This workbook contains multiple worksheets. Select a worksheet to import.")


class DatasetRowLimitError(DatasetValidationError):
    """The dataset exceeds the configured row limit."""


class RuleNotFoundError(DatasetServiceError):
    """The requested validation rule does not exist."""


class RuleConfigError(DatasetValidationError):
    """A validation rule configuration is invalid."""


class ValidationRunNotFoundError(DatasetServiceError):
    """The requested validation run does not exist."""


class AnomalyConfigNotFoundError(DatasetServiceError):
    """The requested anomaly detection configuration does not exist."""


class AnomalyConfigConflictError(DatasetServiceError):
    """A conflicting anomaly configuration already exists."""


class AnomalyRunNotFoundError(DatasetServiceError):
    """The requested anomaly detection run does not exist."""
