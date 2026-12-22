"""经营日期与展示时间使用同一时区。SQLite CURRENT_TIMESTAMP 写入无时区 UTC。"""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.core.config import settings


def business_now() -> datetime:
    return datetime.now(ZoneInfo(settings.business_timezone)).replace(tzinfo=None, microsecond=0)


def audit_time(timestamp: datetime) -> str:
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    local = timestamp.astimezone(ZoneInfo(settings.business_timezone))
    return str(local.replace(tzinfo=None))
