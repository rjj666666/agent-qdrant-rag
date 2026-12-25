from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from config.settings import settings
from config.constants import TeamStatus
from db.base import get_db
from db.crud import  create_user, verify_user_login, list_user_teams
from middleware.auth_middleware import create_access_token
from middleware.limiter import limiter
from middleware.login_lock import incr_login_fail, clear_login_fail, is_user_locked
from schemas.auth_schema import UserCreate, UserLogin, TeamInLoginResponse
from utils.logger import logger

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register")
@limiter.limit(settings.REGISTER_RATE_LIMIT)
def register(
    request: Request,
    req: UserCreate,
    db: Session = Depends(get_db)
):
    request.state.limiter_key = f"ip:{request.client.host}"
    try:
        u = create_user(
            db,
            user_id=req.user_id,
            username=req.username,
            plain_password=req.password,
        )
        return {
            "ok": True,
            "user_id": u.user_id,
            "username": u.username,
            "msg": "注册成功，您现在是游离账号，可以加入或创建团队"
        }
    except ValueError as e:
        logger.warning(f"register fail: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/login")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def login(
    request: Request,
    req: UserLogin,
    db: Session = Depends(get_db)
):
    request.state.limiter_key = f"ip:{request.client.host}"

    # 先判断账号是否被锁定
    if is_user_locked(req.username):
        raise HTTPException(status_code=401, detail="登录失败次数过多，请稍后重试")

    user = verify_user_login(db, req.username, req.password)
    if not user:
        incr_login_fail(req.username)
        raise HTTPException(status_code=401, detail="用户名/密码错误")

    # 登录成功，清除失败计数
    clear_login_fail(req.username)

    rows = list_user_teams(db, user.user_id)
    team_list: list[TeamInLoginResponse] = []
    for mem, team in rows:
        if team.status == TeamStatus.ENABLE:
            team_list.append(TeamInLoginResponse(
                team_id=team.team_id,
                team_name=team.team_name,
                role=mem.role
            ))

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(
        data={"sub": user.user_id},
        expires_delta=access_token_expires
    )

    return {
        "ok": True,
        "access_token": token,
        "token_type": "bearer",
        "user_id": user.user_id,
        "username": user.username,
        "teams": team_list
    }
