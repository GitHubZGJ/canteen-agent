"""数据管理：模拟数据生成与三类 CSV 导入（列校验 + 错误行报告）。

模板是 app/data_templates 下的单一份 CSV，接口原样下发；
导入支持 UTF-8 与 GB18030（Excel 常见），逐行校验，合法行入库、错误行回报。
"""
import csv
import hashlib
import io
import json
import math
import sys
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.analytics_cache import consistent_read
from app.core.business_time import business_now
from app.core.exceptions import ERR_PARAM, BizException
from app.core.sales_rollup import refresh_sales
from app.models import Canteen, DatasetOrigin, Dish, Order, OrderItem, Review, Stall
from app.services.common import log_operation, window_start
from app.services.dataset import generation, lock_for_write, require_current
from app.services.simulation import generate

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "data_templates"
KINDS = ("dishes", "orders", "reviews")
REQUIRED = {
    "dishes": {"stall_name", "name", "price", "cost"},
    "orders": {"order_no", "stall_name", "dish_name", "quantity", "dining_time"},
    "reviews": {"stall_name", "dish_name", "rating"},
}
MAX_AMOUNT = Decimal("99999999.99")  # 数据模型 Numeric(10, 2)
MAX_ROWS = 5000
MAX_BYTES = 5 * 1024 * 1024


def template_csv(kind: str) -> str:
    if kind not in KINDS:
        raise BizException(ERR_PARAM, f"未知模板类型：{kind}")
    return (TEMPLATE_DIR / f"{kind}.csv").read_text(encoding="utf-8")


def generate_simulated(db: Session, days: int, seed: int,
                       end_date: date | None, reset: bool, *, user=None) -> dict:
    end_date = end_date or business_now().date()
    window_start(end_date, days)
    existing = db.scalar(select(func.count(Canteen.id)))
    if existing and not reset:
        raise BizException(ERR_PARAM, "已存在经营数据；如需重建请勾选重置")
    try:
        if user is not None:
            log_operation(db, user.id, "data.generate", "business",
                          f"days={days}, seed={seed}, end={end_date}, reset={reset}")
        return generate(db, days=days, seed=seed, end_date=end_date, reset=reset)
    except IntegrityError as exc:
        raise BizException(ERR_PARAM, "生成失败，已有数据已保留；请核对经营数据及历史记录引用") from exc


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BizException(ERR_PARAM, "CSV 编码无法识别，请使用 UTF-8 或 GB18030")


def _money(value: str | None, field: str) -> Decimal:
    text = (value or "").strip()
    try:
        if "_" in text or len(text) > 64:
            raise ValueError
        amount = Decimal(text)
        if not amount.is_finite() or amount.copy_abs() > MAX_AMOUNT or amount != amount.quantize(Decimal("0.01")):
            raise ValueError
        return amount
    except (InvalidOperation, ValueError):
        raise BizException(ERR_PARAM, f"字段 {field} 金额不合法，最大 99999999.99，精确到分") from None


def _nutrient(value: str, field: str) -> float:
    try:
        number = float(value)
        if not math.isfinite(number) or not 0 <= number <= sys.float_info.max / (2**63):
            raise ValueError
        return number
    except ValueError:
        raise BizException(ERR_PARAM, f"字段 {field} 应是可按销量加权的非负有限数") from None


def _to_int(value: str | None, field: str) -> int:
    text = (value or "").strip()
    if not text.isdecimal() or len(text) > 19 or not 1 <= int(text) < 2**63:
        raise BizException(ERR_PARAM, f"字段 {field} 应是支持范围内的正整数")
    return int(text)


def _split_tags(value: str | None) -> list[str]:
    if not value:
        return []
    for sep in ("，", ","):
        value = value.replace(sep, "|")
    return [t.strip() for t in value.split("|") if t.strip()]


def _parse_dt(value: str | None, field: str) -> datetime:
    text = (value or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise BizException(ERR_PARAM, f"字段 {field} 时间格式应为 YYYY-MM-DD HH:MM:SS")


def _result(imported: int, errors: list[dict]) -> dict:
    return {"total": imported + len(errors), "imported": imported,
            "error_count": len(errors), "errors": errors[:20]}


def _lookup(rows) -> dict:
    # 不同食堂可能有同名档口，同一档口也可能遗留同名菜品。歧义必须显式报错。
    result = {}
    for key, item in rows:
        result[key] = item if key not in result else None
    return result


def _stalls(db):
    return _lookup((s.name, s) for s in db.scalars(select(Stall)))


def _resolve(mapping, key, kind):
    if key not in mapping:
        raise BizException(ERR_PARAM, f"{kind}不存在：{key or '（空）'}")
    if mapping[key] is None:
        raise BizException(ERR_PARAM, f"{kind}重名，无法唯一匹配：{key}")
    return mapping[key]


def _dish_lookup(db):
    stalls = _stalls(db)
    dishes = _lookup(((d.stall_id, d.name), d) for d in db.scalars(select(Dish)))

    def find(row):
        stall = _resolve(stalls, (row.get("stall_name") or "").strip(), "档口")
        dish = _resolve(dishes, (stall.id, (row.get("dish_name") or "").strip()), "菜品")
        return stall, dish

    return find


def _validated_rows(rows, prepare):
    accepted, errors = [], []
    for line_no, row in rows:
        try:
            if None in row:
                raise BizException(ERR_PARAM, "CSV 数据列多于表头，检查含逗号的字段是否加引号")
            accepted.append((line_no, prepare(row)))
        except BizException as exc:
            errors.append({"row": line_no, "msg": exc.msg[:200]})
    return accepted, errors


def _import_rows(rows, save_row) -> dict:
    accepted, errors = _validated_rows(rows, save_row)
    return _result(len(accepted), errors)


def _import_dishes(db: Session, rows: list[tuple[int, dict]], canteen_name: str | None = None) -> dict:
    stalls = _stalls(db)
    existing = set(db.execute(select(Dish.stall_id, Dish.name)).all())
    canteen = db.scalar(select(Canteen).where(Canteen.name == canteen_name)) if canteen_name else None
    created = 0

    def resolve_stall(stall_name: str) -> Stall:
        nonlocal canteen, created
        if not canteen_name or stall_name in stalls:
            stall = _resolve(stalls, stall_name, "档口")
            if canteen_name and (canteen is None or stall.canteen_id != canteen.id):
                raise BizException(ERR_PARAM, f"同名档口已属于其他食堂：{stall_name}")
            return stall
        if not 1 <= len(stall_name) <= 64 or not stall_name.isprintable():
            raise BizException(ERR_PARAM, "档口名须为 1 至 64 个可显示字符")
        # 只为通过菜品校验的行建档。食堂、档口、菜品和审计由外层统一提交。
        if canteen is None:
            canteen = Canteen(name=canteen_name)
            db.add(canteen)
            db.flush()
        stall = Stall(canteen_id=canteen.id, name=stall_name, category="其他")
        db.add(stall)
        db.flush()
        stalls[stall_name] = stall
        created += 1
        return stall

    def save_row(row):
        stall_name = (row.get("stall_name") or "").strip()
        name = (row.get("name") or "").strip()
        if not name:
            raise BizException(ERR_PARAM, "菜品名称为空")
        category = (row.get("category") or "").strip() or "其他"
        if not name.isprintable() or not category.isprintable():
            raise BizException(ERR_PARAM, "菜名和品类不能含控制字符")
        if len(name) > 64 or len(category) > 32:
            raise BizException(ERR_PARAM, "菜名最多 64 个字符，品类最多 32 个字符")
        price = _money(row.get("price"), "price")
        cost = _money(row.get("cost"), "cost")
        if price <= 0 or cost < 0 or cost >= price:
            raise BizException(ERR_PARAM, "价格或成本不合法（需 0 ≤ 成本 < 价格）")
        nutrition = {}
        for key in ("calories", "protein_g", "fat_g", "carbs_g"):
            value = (row.get(key) or "").strip()
            if value:
                nutrition[key] = _nutrient(value, key)
        stall = resolve_stall(stall_name)
        if (stall.id, name) in existing:
            raise BizException(ERR_PARAM, f"档口内已存在同名菜品：{name}")
        db.add(Dish(stall_id=stall.id, name=name,
                    category=category,
                    price=price, cost=cost, tags=_split_tags(row.get("tags")),
                    nutrition_json=nutrition or {"note": "CSV 导入，营养未提供"}))
        existing.add((stall.id, name))

    result = _import_rows(rows, save_row)
    if canteen_name:
        result["created_stalls"] = created
    return result


def _order_ids(db, numbers):
    found = {}
    for offset in range(0, len(numbers), 500):
        stmt = select(Order.order_no, Order.id).where(Order.order_no.in_(numbers[offset:offset + 500]))
        found.update(db.execute(stmt).all())
    return found


def _dining_time(value: str | None, today: date) -> datetime:
    dining_time = _parse_dt(value, "dining_time")
    if dining_time.date() > today:
        raise BizException(ERR_PARAM, f"就餐日期不能晚于当前营业日 {today}，请检查年份")
    return dining_time


@consistent_read
def order_time(db: Session, order_no: str) -> dict:
    row = db.execute(select(Order, Stall.name, Canteen.name).select_from(Order)
                     .join(Stall, Stall.id == Order.stall_id).join(Canteen, Canteen.id == Order.canteen_id)
                     .where(Order.order_no == order_no.strip()).execution_options(populate_existing=True)).one_or_none()
    if not row:
        raise BizException(1002, "未找到该订单，请核对订单号", http_status=404)
    order, stall, canteen = row
    return {"order_no": order.order_no, "order_id": order.id, "dining_time": str(order.dining_time),
            "generation": generation(db), "stall": stall, "canteen": canteen, "amount": float(order.amount)}


def correct_order_time(db: Session, user, order_no: str, order_id: int, expected_time: str,
                       expected_generation: int, dining_time: str) -> dict:
    """只改时间。比较页面核对过的原值，串行化更正、重建与汇总刷新。"""
    corrected = _dining_time(dining_time, business_now().date())
    lock_for_write(db)
    current = order_time(db, order_no)
    require_current(expected_generation, current["generation"])
    if current["order_id"] != order_id or current["dining_time"] != expected_time:
        raise BizException(ERR_PARAM, "订单已变化，请重新查询后再更正", http_status=409)
    order = db.get(Order, order_id, populate_existing=True)
    if order.dining_time == corrected:
        raise BizException(ERR_PARAM, "新时间与原时间相同")
    order.dining_time = corrected
    log_operation(db, user.id, "data.correct_time", f"order:{order.id}",
                  f"{expected_time} -> {corrected}, generation={expected_generation}")
    db.flush()
    refresh_sales(db.connection())
    db.commit()
    return {**current, "dining_time": str(corrected)}


def _import_orders(db: Session, rows: list[tuple[int, dict]]) -> dict:
    lookup = _dish_lookup(db)
    numbers = [(row.get("order_no") or "").strip() for _, row in rows]
    seen = set(_order_ids(db, numbers))
    orders, items = [], []
    today = business_now().date()

    def save_row(row):
        order_no = (row.get("order_no") or "").strip()
        if not order_no:
            raise BizException(ERR_PARAM, "订单号为空")
        if not order_no.isprintable():
            raise BizException(ERR_PARAM, "订单号不能包含控制字符")
        if len(order_no) > 32:
            raise BizException(ERR_PARAM, "订单号最多 32 个字符")
        if order_no in seen:
            raise BizException(ERR_PARAM, f"订单号重复：{order_no}")
        stall, dish = lookup(row)
        quantity = _to_int(row.get("quantity"), "quantity")
        dining_time = _dining_time(row.get("dining_time"), today)
        channel = (row.get("channel") or "dine_in").strip()
        if channel not in ("dine_in", "takeout"):
            raise BizException(ERR_PARAM, "channel 只能是 dine_in 或 takeout")
        people = _to_int(row.get("people_count") or "1", "people_count")
        amount = Decimal(str(dish.price)) * quantity
        if amount > MAX_AMOUNT:
            raise BizException(ERR_PARAM, "订单金额超出上限 99999999.99")
        orders.append({"order_no": order_no, "canteen_id": stall.canteen_id, "stall_id": stall.id,
                       "channel": channel, "dining_time": dining_time, "amount": amount,
                       "people_count": people})
        items.append({"dish_id": dish.id, "quantity": quantity, "price": dish.price, "amount": amount})
        seen.add(order_no)

    result = _import_rows(rows, save_row)
    if orders:
        db.execute(insert(Order), orders)
        ids = _order_ids(db, [order["order_no"] for order in orders])
        db.execute(insert(OrderItem), [
            {**item, "order_id": ids[order["order_no"]]}
            for order, item in zip(orders, items, strict=True)
        ])
    return result


def _review_fingerprint(review: Review, timestamp: str) -> str:
    fields = [review.dish_id, review.rating, review.content, review.tags, timestamp]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def _existing_review_keys(db: Session, candidates: list[tuple[int, Review]]) -> set[str]:
    keys = list({review.import_key for _, review in candidates})
    existing = set()
    for offset in range(0, len(keys), 500):
        existing.update(db.scalars(select(Review.import_key).where(Review.import_key.in_(keys[offset:offset + 500]))))

    # 升级前的 CSV 没有来源编号，按原始字段核对。只读历史记录，不改写或删除旧评价。
    unresolved = {r.dish_id for _, r in candidates if r.import_key.startswith("row:")}
    if unresolved:
        counts = Counter()
        legacy = select(Review).where(Review.import_key.is_(None), Review.order_id.is_(None))
        for review in db.scalars(legacy.execution_options(yield_per=500)):
            if review.dish_id in unresolved:
                for stamp in ("", str(review.created_at)):
                    signature = _review_fingerprint(review, stamp)
                    counts[signature] += 1
                    existing.add(f"row:{signature}:{counts[signature]}")
    return existing


def _import_reviews(db: Session, rows: list[tuple[int, dict]]) -> dict:
    lookup = _dish_lookup(db)
    occurrences = Counter()
    now = business_now()

    def prepare(row):
        _, dish = lookup(row)
        rating = _to_int(row.get("rating"), "rating")
        if rating > 5:
            raise BizException(ERR_PARAM, "rating 应在 1～5")
        created_text = (row.get("created_at") or "").strip()
        created_at = _parse_dt(created_text, "created_at") if created_text else now
        review = Review(order_id=None, dish_id=dish.id, rating=rating, content=(row.get("content") or "").strip(),
                        tags=_split_tags(row.get("tags")), sentiment="pos" if rating >= 4 else "neu" if rating == 3 else "neg",
                        created_at=created_at)
        external_id = (row.get("review_id") or "").strip()
        if external_id:
            if len(external_id) > 128 or not external_id.isprintable():
                raise BizException(ERR_PARAM, "review_id 须为 1 至 128 个可显示字符")
            review.import_key = "id:" + hashlib.sha256(external_id.encode()).hexdigest()
        else:
            # 不使用行号和导入时刻。重排、修正错误行后仍可重传，单个文件内的同内容评价按出现次数保留。
            signature = _review_fingerprint(review, str(created_at) if created_text else "")
            occurrences[signature] += 1
            review.import_key = f"row:{signature}:{occurrences[signature]}"
        return review

    candidates, errors = _validated_rows(rows, prepare)
    known = _existing_review_keys(db, candidates)
    for line, review in candidates:
        if review.import_key in known:
            errors.append({"row": line, "msg": "评价已导入，未重复计分。如为不同评价，请提供唯一 review_id"})
            continue
        db.add(review)
        known.add(review.import_key)
    return _result(len(rows) - len(errors), sorted(errors, key=lambda e: e["row"]))


def _read_rows(kind: str, raw: bytes) -> list[tuple[int, dict]]:
    if kind not in KINDS:
        raise BizException(ERR_PARAM, f"未知导入类型：{kind}")
    if len(raw) > MAX_BYTES:
        raise BizException(ERR_PARAM, "文件超过 5 MB 上限")
    reader = csv.reader(io.StringIO(_decode(raw), newline=""), strict=True)
    try:
        headers = [h.strip() for h in next(reader, [])]
        if not headers or not all(headers):
            raise BizException(ERR_PARAM, "CSV 为空或缺少表头")
        if len(set(headers)) != len(headers):
            raise BizException(ERR_PARAM, "CSV 表头包含重复列")
        missing = REQUIRED[kind] - set(headers)
        if missing:
            raise BizException(ERR_PARAM, f"缺少必需列：{'、'.join(sorted(missing))}")
        rows = []
        while True:
            line_no = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                return rows
            if not values:
                continue
            if len(rows) >= MAX_ROWS:
                raise BizException(ERR_PARAM, f"单次最多导入 {MAX_ROWS} 行")
            row = dict(zip(headers, values, strict=False))
            if len(values) > len(headers):
                row[None] = True
            rows.append((line_no, row))
    except csv.Error as exc:
        raise BizException(ERR_PARAM, f"CSV 第 {reader.line_num} 行格式错误或字段过长") from exc


def import_csv(db: Session, kind: str, raw: bytes, *, user=None, canteen_name: str | None = None) -> dict:
    if canteen_name is not None:
        canteen_name = canteen_name.strip()
        if kind != "dishes" or not 1 <= len(canteen_name) <= 64 or not canteen_name.isprintable():
            raise BizException(ERR_PARAM, "仅菜品导入可指定食堂，名称须为 1 至 64 个可显示字符")
    rows = _read_rows(kind, raw)
    try:
        lock_for_write(db)
        if user is not None:
            # 在建立名称、订单号索引前进入写事务，避免并发导入读到同一批旧记录。
            log_operation(db, user.id, "data.import", kind, f"rows={len(rows)}")
            db.flush()
        if kind == "dishes":
            result = _import_dishes(db, rows, canteen_name)
        elif kind == "orders":
            result = _import_orders(db, rows)
        else:
            result = _import_reviews(db, rows)
        if result["imported"]:
            db.merge(DatasetOrigin(id=1, source="csv", details={"kind": kind, "rows": result["imported"]}))
            if kind == "orders":
                refresh_sales(db.connection())
        db.commit()
        return result
    except IntegrityError as exc:
        db.rollback()
        raise BizException(ERR_PARAM, "导入数据与已有记录冲突，本次写入已回滚") from exc
