"""统一响应 {code, msg, data}，0 表示成功。"""
from typing import Any


def ok(data: Any = None, msg: str = "ok") -> dict:
    return {"code": 0, "msg": msg, "data": data}
