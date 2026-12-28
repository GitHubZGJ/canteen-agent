"""登录参数。"""
from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=72, repr=False)

    @field_validator("username")
    @classmethod
    def valid_username(cls, value: str) -> str:
        if not value.strip() or not value.isprintable():
            raise ValueError("用户名不能为空或包含控制字符")
        return value

    @field_validator("password")
    @classmethod
    def valid_password(cls, value: str) -> str:
        # bcrypt 的限制按字节计算。不要截断、去空格或对密码做 Unicode 归一化。
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码 UTF-8 编码后最多 72 字节")
        return value
