"""所有来自客户端和模型的数据库主键均应能安全绑定至有符号 64 位整数列。"""
from typing import Annotated

from fastapi import Path
from pydantic import Field

MAX_ID = 2**63 - 1
MAX_PAGE = MAX_ID // 100
RecordId = Annotated[int, Field(ge=1, le=MAX_ID)]
PathId = Annotated[int, Path(ge=1, le=MAX_ID)]
