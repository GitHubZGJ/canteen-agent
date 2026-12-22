"""建议工单入参。"""
import json
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import RecordId

SuggestionType = Literal["menu_change", "forecast_adjust", "promotion", "other"]


def check_content(value: dict) -> dict:
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("工单内容必须是可序列化的 JSON，数值必须有限") from exc
    return value


class SuggestionCreate(BaseModel):
    type: SuggestionType = "other"
    title: str = Field(min_length=2, max_length=120)
    content: dict = Field(default_factory=dict)
    run_id: RecordId | None = None

    _validate_content = field_validator("content")(check_content)


class ReviewIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=500)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=500)
