from pydantic import BaseModel, Field


class RuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    rule_type: str
    column_index: int = Field(ge=0)
    config: dict = Field(default_factory=dict)
    enabled: bool = True


class RuleUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    rule_type: str
    column_index: int = Field(ge=0)
    config: dict = Field(default_factory=dict)
    enabled: bool = True


class RuleToggle(BaseModel):
    enabled: bool


class RuleOut(BaseModel):
    id: str
    dataset_id: str
    name: str
    description: str
    rule_type: str
    column_index: int
    column_name: str | None = None
    config: dict
    enabled: bool
    created_at: str
    updated_at: str


class RuleListResponse(BaseModel):
    rules: list[RuleOut]


class RuleResult(BaseModel):
    rule_id: str
    rule_name: str
    rule_type: str
    column_index: int
    column_name: str
    records_evaluated: int
    passing_records: int
    failing_records: int
    pass_percentage: float


class FailureOut(BaseModel):
    id: int
    run_id: str
    rule_id: str
    rule_name: str
    column_index: int
    column_name: str
    row_index: int
    row_number: int
    original_value: str
    failure_kind: str
    failure_reason: str


class RunSummary(BaseModel):
    id: str
    dataset_id: str
    rules_total: int
    rules_evaluated: int
    rules_passed: int
    rules_failed: int
    records_evaluated: int
    cell_evaluations: int
    total_failures: int
    pass_percentage: float
    started_at: str
    finished_at: str


class RunListResponse(BaseModel):
    runs: list[RunSummary]


class RunDetail(BaseModel):
    run: RunSummary
    results: list[RuleResult]
    failures: list[FailureOut]
    failures_total: int
    failures_returned: int
