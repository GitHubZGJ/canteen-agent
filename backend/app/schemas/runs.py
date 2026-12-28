"""预测与优化运行的入参。"""
from pydantic import Field, StrictFloat

from app.schemas.common import InputDate, InputModel, RecordId


class ForecastRequest(InputModel):
    start: InputDate | None = None
    end: InputDate | None = None
    dish_id: RecordId | None = None
    horizon: int = Field(14, strict=True, ge=7, le=28)
    safety_factor: float = Field(1.1, strict=True, ge=1.0, le=1.5)


class OptimizationRequest(InputModel):
    weights: dict[str, StrictFloat] | None = Field(default=None, max_length=4)
    protected: list[RecordId] = Field(default_factory=list, max_length=5000)
    period_days: int = Field(30, strict=True, ge=7, le=180)
