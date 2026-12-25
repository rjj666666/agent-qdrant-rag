# schemas/auth_schema.py
import re

from pydantic import BaseModel, Field, field_validator
from datetime import datetime
from config.constants import UserRole


class UserCreate(BaseModel):
    user_id: str = Field(..., min_length=2, max_length=64, description="自定义用户ID")
    username: str = Field(..., min_length=2, max_length=64, description="用户名")
    password: str = Field(..., min_length=6, max_length=64, description="密码")

    @field_validator("password")
    def check_password_complexity(cls, v: str):
        # 至少一个小写、一个大写、一个数字
        if not re.search(r"[a-z]", v):
            raise ValueError("密码必须包含小写英文字母")
        if not re.search(r"[A-Z]", v):
            raise ValueError("密码必须包含大写英文字母")
        if not re.search(r"[0-9]", v):
            raise ValueError("密码必须包含数字")
        return v


class UserLogin(BaseModel):
    username: str
    password: str


class TeamInLoginResponse(BaseModel):
    team_id: str
    team_name: str
    role: str

    class Config:
        from_attributes = True


class LoginResponse(BaseModel):
    access_token: str
    token_type: str
    user_id: str
    username: str
    teams: list[TeamInLoginResponse]


# 新增 UserResponse，给 __init__.py 导入用
class UserResponse(BaseModel):
    user_id: str
    username: str
    is_deleted: bool
    create_time: datetime
    update_time: datetime

    class Config:
        from_attributes = True
