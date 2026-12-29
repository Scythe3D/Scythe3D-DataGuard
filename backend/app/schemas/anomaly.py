from pydantic import BaseModel, Field


class MethodParam(BaseModel):
    name: str
    label: str
    kind: str  # "number" | "integer" | "date" | "text"
    required: bool = False
    default: float | int | str | None = None
    minimum: float | int | None = None
    maximum: float | int | None = None


class MethodDescriptor(BaseModel):
    method: str
    label: str
    description: str
    limitation: str
    applicable_types: list[str]
    params: list[MethodParam]


class MethodListResponse(BaseModel):
    methods: list[MethodDescriptor]


class AnomalyConfigCreate(BaseModel):
    column_index: int = Field(ge=0)
    method: str
    params: dict = Field(default_factory=dict)
    enabled: bool = True


class AnomalyConfigUpdate(BaseModel):
    column_index: int = Field(ge=0)
    method: str
    params: dict = Field(default_factory=dict)
    enabled: bool = True


class AnomalyConfigToggle(BaseModel):
    enabled: bool


class AnomalyConfigOut(BaseModel):
    id: str
    dataset_id: str
    column_index: int
    column_name: str | None = None
    inferred_type: str | None = None
    method: str
    params: dict
    enabled: bool
    created_at: str
    updated_at: str


class AnomalyConfigListResponse(BaseModel):
    configs: list[AnomalyConfigOut]


class ConfigRunNote(BaseModel):
    config_id: str
    column_index: int
    column_name: str
    method: str
    status: str  # "completed" | "skipped"
    note: str | None = None
    anomalies: int = 0


class AnomalyRunSummary(BaseModel):
    id: str
    dataset_id: str
    configs_run: int
    columns_analyzed: int
    records_evaluated: int
    anomalies_found: int
    started_at: str
    finished_at: str


class AnomalyRunListResponse(BaseModel):
    runs: list[AnomalyRunSummary]


class AnomalyResultOut(BaseModel):
    id: int
    run_id: str
    config_id: str
    column_index: int
    column_name: str
    row_index: int
    row_number: int
    original_value: str
    method: str
    observed_value: str
    expected: str
    explanation: str
    detected_at: str


class AnomalyRunDetail(BaseModel):
    run: AnomalyRunSummary
    notes: list[ConfigRunNote]
    anomalies: list[AnomalyResultOut]
    anomalies_total: int
    anomalies_returned: int
