"""数据管理接口：模拟数据生成、CSV 模板下载与导入（经理及以上可写）。"""
from datetime import date

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_manager
from app.core.response import ok
from app.schemas.common import RecordId
from app.services import data_service

router = APIRouter(prefix="/api/data", tags=["数据管理"],
                   dependencies=[Depends(get_current_user)])


class GenerateIn(BaseModel):
    days: int = Field(180, ge=30, le=365)
    seed: int = Field(42, ge=0, le=999999)
    end_date: date | None = None
    reset: bool = False


class FindOrder(BaseModel):
    order_no: str = Field(min_length=1, max_length=32)


class CorrectOrderTime(FindOrder):
    order_id: RecordId
    expected_time: str = Field(min_length=10, max_length=32)
    expected_generation: int = Field(ge=0)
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


@router.post("/import")
def import_csv(kind: str = Form(...), file: UploadFile = File(...),
               canteen_name: str | None = Form(None), db: Session = Depends(get_db),
               user=Depends(require_manager)):
    raw = file.file.read(data_service.MAX_BYTES + 1)
    return ok(data_service.import_csv(db, kind, raw, user=user, canteen_name=canteen_name))
