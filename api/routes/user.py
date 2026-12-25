from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from db.base import get_db
from db.crud import  list_user_teams, has_personal_knowledge_base
from db.models import User
from middleware.auth_middleware import get_current_user
from middleware.limiter import limiter
from utils.logger import logger

router = APIRouter(prefix="/user", tags=["user"])


@router.get("/me")
@limiter.limit("120/minute")
def get_me(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    try:
        rows = list_user_teams(db, current_user.user_id)
        team_list = []
        for mem, team in rows:
            team_list.append({
                "team_id": team.team_id,
                "team_name": team.team_name,
                "role": mem.role
            })
        return {
            "user_id": current_user.user_id,
            "username": current_user.username,
            "team_list": team_list
        }
    except Exception as e:
        logger.exception("get_me 接口异常")
        raise


@router.get("/has-personal-kb")
@limiter.limit("120/minute")
def check_has_personal_kb(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """判断当前用户是否创建过个人知识库（KnowledgeBase）"""
    request.state.limiter_key = f"user:{current_user.user_id}"
    try:
        exists = has_personal_knowledge_base(db, current_user.user_id)
        return {"has_personal_kb": exists}
    except Exception as e:
        logger.exception("check_has_personal_kb 异常")
        raise
