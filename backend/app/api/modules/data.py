"""数据管理接口：模拟数据生成、CSV 模板下载与导入（经理及以上可写）。"""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from pydantic import ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from app.core.database import get_db
from app.core.deps import get_current_user, require_manager
from app.core.exceptions import ERR_PARAM, BizException
from app.core.response import ok
from app.schemas.common import MAX_ID, InputDate, InputModel, RecordId
from app.services import data_service

router = APIRouter(prefix="/api/data", tags=["数据管理"],
                   dependencies=[Depends(get_current_user)])


class GenerateIn(InputModel):
    days: int = Field(180, strict=True, ge=30, le=365)
    seed: int = Field(42, strict=True, ge=0, le=999999)
    end_date: InputDate | None = None
    reset: StrictBool = False


class FindOrder(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    order_no: str = Field(min_length=1, max_length=32)


class CorrectOrderTime(FindOrder):
    order_id: RecordId
    expected_time: str = Field(min_length=10, max_length=32)
    expected_generation: int = Field(strict=True, ge=0, le=MAX_ID)
    dining_time: str = Field(min_length=10, max_length=32)


@router.post("/orders/lookup", dependencies=[Depends(require_manager)])
def lookup_order(body: FindOrder, db: Session = Depends(get_db)):
    return ok(data_service.order_time(db, body.order_no))


@router.post("/orders/time")
def correct_order(body: CorrectOrderTime, db: Session = Depends(get_db), user=Depends(require_manager)):
    return ok(data_service.correct_order_time(db, user, **body.model_dump()))


@router.get("/templates/{kind}")
def download_template(kind: str):
    content = data_service.template_csv(kind)
    return PlainTextResponse(content, media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition":
                                      f'attachment; filename="{kind}-template.csv"'})


@router.post("/generate")
def generate(body: GenerateIn, db: Session = Depends(get_db),
             user=Depends(require_manager)):
    return ok(data_service.generate_simulated(db, body.days, body.seed, body.end_date, body.reset, user=user))


# 不在路由签名上声明 File/Form。先完成经理权限验证，再解析受限表单。
UPLOAD_BODY = {"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
    "type": "object", "required": ["kind", "file"], "additionalProperties": False,
    "properties": {"kind": {"type": "string", "enum": list(data_service.KINDS)},
                   "file": {"type": "string", "format": "binary"},
                   "canteen_name": {"type": "string", "maxLength": 64}},
}}}}}


@router.post("/import", openapi_extra=UPLOAD_BODY)
async def import_csv(request: Request, db: Session = Depends(get_db), user=Depends(require_manager)):
    try:
        async with request.form(max_files=1, max_fields=2, max_part_size=4096) as form:
            kind, file, name = form.get("kind"), form.get("file"), form.get("canteen_name")
            if (set(form) - {"kind", "file", "canteen_name"} or len(form.multi_items()) != len(form)
                    or kind not in data_service.KINDS or not isinstance(file, UploadFile)
                    or (name is not None and not isinstance(name, str))):
                raise BizException(ERR_PARAM, "请提供有效的导入类型和单个 CSV 文件，字段不能重复")
            raw = await file.read(data_service.MAX_BYTES + 1)
    except HTTPException as exc:
        raise BizException(ERR_PARAM, "导入表单格式或大小无效") from exc
    result = await run_in_threadpool(data_service.import_csv, db, kind, raw, user=user, canteen_name=name)
    return ok(result)
