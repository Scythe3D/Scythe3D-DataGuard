from pydantic import BaseModel, Field


class DatasetSummary(BaseModel):
    id: str
    original_filename: str
    file_format: str
    worksheet_name: str | None = None
    row_count: int
    column_count: int
    file_size_bytes: int
    uploaded_at: str
    encoding: str | None = None
    delimiter: str | None = None


class DatasetListResponse(BaseModel):
    datasets: list[DatasetSummary]


class TypeDistribution(BaseModel):
    inferred_type: str
    count: int


class DatasetOverview(BaseModel):
    row_count: int
    column_count: int
    memory_usage_bytes: int
    duplicate_row_count: int
    missing_cell_count: int
    completeness_percentage: float = Field(ge=0, le=100)
    type_distribution: list[TypeDistribution]


class TopValue(BaseModel):
    value: str
    count: int
    percentage: float = Field(ge=0, le=100)


class NumericStats(BaseModel):
    minimum: float | None = None
    maximum: float | None = None
    mean: float | None = None
    median: float | None = None
    stddev: float | None = None
    q1: float | None = None
    q2: float | None = None
    q3: float | None = None


class TextStats(BaseModel):
    top_values: list[TopValue]
    distinct_count: int


class DateStats(BaseModel):
    earliest: str | None = None
    latest: str | None = None
    invalid_date_count: int


class ColumnProfile(BaseModel):
    column_index: int
    name: str
    inferred_type: str
    non_null_count: int
    missing_count: int
    missing_percentage: float = Field(ge=0, le=100)
    unique_count: int
    duplicate_value_count: int
    empty_value_count: int
    whitespace_only_count: int
    numeric_stats: NumericStats | None = None
    text_stats: TextStats | None = None
    date_stats: DateStats | None = None


class DatasetProfile(BaseModel):
    dataset: DatasetSummary
    overview: DatasetOverview
    columns: list[ColumnProfile]
