"""工具注册表：智能体触达数据的唯一入口，负责 schema 校验与审计元信息。"""
import json
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from app.core.deps import require_manager
from app.core.exceptions import ERR_PARAM, BizException


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel]
    func: Callable
    write: bool | Callable[[BaseModel], bool] = False


TOOLS: dict[str, ToolSpec] = {}


def tool(name: str, description: str, args_model: type[BaseModel], write: bool | Callable[[BaseModel], bool] = False):
    def decorator(func: Callable) -> Callable:
        TOOLS[name] = ToolSpec(name=name, description=description,
                               args_model=args_model, func=func, write=write)
        return func

    return decorator


def openai_tools() -> list[dict]:
    return [
        {"type": "function",
         "function": {"name": spec.name, "description": spec.description,
                      "parameters": spec.args_model.model_json_schema()}}
        for spec in TOOLS.values()
    ]


def execute_tool(db, user, name: str, args: dict | None, *,
                 seen_writes: set[tuple[str, str]] | None = None,
                 allowed_writes: frozenset[str] = frozenset(), forecast_dish_id: int | None = None) -> dict:
    spec = TOOLS.get(name)
    if spec is None:
        raise BizException(ERR_PARAM, f"未知工具：{name}")
    if spec.write is True:
        require_manager(user)
    if not isinstance(args, dict):
        raise BizException(ERR_PARAM, "工具参数必须为合法 JSON 对象")
    try:
        parsed = spec.args_model.model_validate(args, extra="forbid")
    except ValidationError as exc:
        first = exc.errors()[0]
        raise BizException(ERR_PARAM, f"工具参数校验失败：{first.get('loc')} {first.get('msg')}")
    write = spec.write(parsed) if callable(spec.write) else spec.write
    if write and callable(spec.write):
        require_manager(user)
    if write and name not in allowed_writes:
        raise BizException(ERR_PARAM, "本轮没有明确请求此写操作，未执行。请单独发送保存指令。")
    if write and name == "forecast_demand" and parsed.dish_id != forecast_dish_id:
        raise BizException(ERR_PARAM, "回测菜品与本轮指定的编号不一致，未执行。")
    if write and seen_writes is not None:
        key = (name, json.dumps(parsed.model_dump(mode="json"), sort_keys=True, allow_nan=False))
        if key in seen_writes:
            raise BizException(ERR_PARAM, "本轮已完成相同写操作，未重复执行")
        result = spec.func(db, user, **parsed.model_dump())
        seen_writes.add(key)
        return result
    return spec.func(db, user, **parsed.model_dump())


def summarize_result(result: dict, limit: int = 600) -> str:
    text = json.dumps(result, ensure_ascii=False)
    return text[:limit]
