"""环境配置：只读项目根目录 .env，缺省值保证无 Key 可跑。"""
import os
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> 上溯 2 级到后端目录（容器内为 /app，不受镜像布局影响）
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'canteen.db').as_posix()}"
    jwt_secret: str = ""
    jwt_expire_hours: int = Field(24, gt=0)
    jwt_algorithm: str = "HS256"
    seed_demo_users: bool = False
    business_timezone: str = "Asia/Shanghai"

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    agent_max_steps: int = Field(8, gt=0)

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
