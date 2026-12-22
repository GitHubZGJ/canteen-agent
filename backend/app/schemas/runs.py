"""预测与优化运行的入参。"""
from datetime import date

from pydantic import BaseModel, Field, FiniteFloat

from app.schemas.common import RecordId


class ForecastRequest(BaseModel):
    start: date | None = None
    end: date | None = None
    dish_id: RecordId | None = None
    horizon: int = Field(14, ge=7, le=28)
    safety_factor: float = Field(1.1, ge=1.0, le=1.5)


class OptimizationRequest(BaseModel):
    weights: dict[str, FiniteFloat] | None = None
    protected: list[RecordId] = Field(default_factory=list)
    period_days: int = Field(30, ge=7, le=180)
