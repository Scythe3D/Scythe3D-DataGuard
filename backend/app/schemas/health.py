from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(examples=["ok"])
    service: str
    version: str
    database: str
    uptime_seconds: float | None = None
    data_bytes: int | None = None
