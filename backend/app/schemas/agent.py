"""智能体会话入参。"""
from typing import Literal

from pydantic import ConfigDict, Field

from app.schemas.common import InputModel


class SessionCreate(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(default="新会话", min_length=1, max_length=120)
    mode: Literal["auto", "rule"] = "auto"


class MessageIn(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=2000)
