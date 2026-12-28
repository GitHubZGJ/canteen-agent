"""环境配置：只读项目根目录 .env，缺省值保证无 Key 可跑。"""
import os
from ipaddress import ip_address
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> 上溯 2 级到后端目录（容器内为 /app，不受镜像布局影响）
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


def is_loopback(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        return ip_address(host or "").is_loopback
    except ValueError:
        return False


def model_endpoint(value: str) -> str:
    """仅允许无凭据的 HTTPS 服务或本机回环 HTTP。校验实际 HTTP 客户端解析的目标。"""
    if not value:
        return ""
    message = "模型地址须为 HTTPS 或本机回环 HTTP，不能含用户信息、查询参数或片段"
    try:
        url = urlsplit(value)
        target = httpx.URL(value)
        if (not url.hostname or url.username is not None or url.password is not None
                or any(char in value for char in ("?", "#", "\\", "%00"))
                or any(char.isspace() or not char.isprintable() for char in value)
                or not target.host or target.host.lower() != url.hostname.lower()
                or target.scheme != url.scheme or url.port == 0
                or (url.scheme != "https" and not (url.scheme == "http" and is_loopback(url.hostname)))):
            raise ValueError(message)
    except (ValueError, httpx.InvalidURL, UnicodeError):
        raise ValueError(message) from None
    return value.rstrip("/")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    database_url: str = Field(f"sqlite:///{(PROJECT_ROOT / 'data' / 'canteen.db').as_posix()}", repr=False)
    jwt_secret: str = Field("", repr=False)
    jwt_expire_hours: int = Field(24, gt=0, le=8760)
    jwt_algorithm: Literal["HS256"] = "HS256"
    seed_demo_users: bool = False
    business_timezone: str = "Asia/Shanghai"

    llm_base_url: str = Field("", max_length=1024)
    llm_api_key: str = Field("", max_length=4096, repr=False)
    llm_model: str = Field("", max_length=160)
    agent_max_steps: int = Field(8, gt=0, le=64)

    _endpoint = field_validator("llm_base_url")(model_endpoint)

    @field_validator("llm_api_key")
    @classmethod
    def validate_api_key(cls, value):
        if any(not 33 <= ord(char) <= 126 for char in value):
            raise ValueError("LLM_API_KEY 含不适合请求头的字符")
        return value

    @field_validator("business_timezone")
    @classmethod
    def validate_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("BUSINESS_TIMEZONE 应为有效的 IANA 时区名") from exc
        return value

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key and self.llm_base_url and self.llm_model)

    def validate_signing_key(self) -> None:
        if len(self.jwt_secret.strip().encode()) < 32:
            raise ValueError("请配置至少 32 字节的随机 JWT_SECRET")


settings = Settings(_env_file=os.environ.get("CANTEEN_ENV_FILE", PROJECT_ROOT / ".env"))
