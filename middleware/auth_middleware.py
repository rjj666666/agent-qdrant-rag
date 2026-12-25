# middleware/auth_middleware.py
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from config.settings import settings
from config.constants import TeamStatus
from db.models import SessionLocal, User, TeamMembership
from db.crud import get_user_by_id, get_team_by_id, get_membership

security = HTTPBearer()

# 获取数据库会话
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=120)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


async def get_current_user(
    cred: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="token 无效或已过期",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        token = cred.credentials
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = get_user_by_id(db, user_id=user_id)
    if user is None:
        raise credentials_exception
    return user


# 和 audit.py 导入名称对齐：get_current_team_member
def get_current_team_member(db: Session, current_user: User, team_id: str) -> TeamMembership:
    """
    校验：
    1. 团队存在并且启用
    2. 用户是该团队活跃成员
    返回 TeamMembership 对象，后续拿 .role
    """
    team = get_team_by_id(db, team_id=team_id)
    if not team or team.status != TeamStatus.ENABLE:
        raise HTTPException(status_code=403, detail="团队不存在或已禁用")

    member = get_membership(db, team_id, current_user.user_id)
    if not member:
        raise HTTPException(status_code=403, detail="你不是该团队成员，无权访问")
    return member


# 给 session.py 使用：get_current_user_and_check_team
def get_current_user_and_check_team(team_id: str, current_user: User, db: Session):
    """
    校验当前用户属于指定团队，返回成员信息
    """
    return get_current_team_member(db, current_user, team_id)
