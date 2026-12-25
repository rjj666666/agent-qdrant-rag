from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
import uuid

from db.base import get_db
from db.crud import  get_session_by_id, list_session_by_user, create_chat_session, update_session_messages, delete_session_soft
from db.models import User
from middleware.auth_middleware import get_current_user, get_current_user_and_check_team
from middleware.limiter import limiter
from schemas import SessionSaveReq
from utils.logger import logger

router = APIRouter(prefix="/session", tags=["session"])

# 常量
MAX_TITLE_LEN = 128
MAX_MESSAGE_JSON_LEN = 2 * 1024 * 1024  # 2MB
SESSION_ID_PATTERN = "^[0-9a-fA-F-]{36}$"


def is_valid_session_id(sid: str) -> bool:
    try:
        uuid.UUID(sid)
        return True
    except ValueError:
        return False


def check_session_owner(sess, current_user: User):
    if sess.ask_user_id != current_user.user_id:
        logger.warning(f"user {current_user.user_id} try access session {sess.session_id} owner {sess.ask_user_id}")
        raise HTTPException(status_code=403, detail="无权访问该会话，不属于你")


@router.get("/list")
@limiter.limit("120/minute")
def session_list(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    team_id = current_user.team_id
    _ = get_current_user_and_check_team(team_id, current_user, db)
    uid = current_user.user_id
    sess_list = list_session_by_user(db, team_id, uid)
    return {
        "list": [
            {
                "session_id": s.session_id,
                "title": s.title,
                "update_time": s.update_time
            }
            for s in sess_list
        ]
    }


@router.post("/save")
@limiter.limit("60/minute")
def session_save(
    request: Request,
    req: SessionSaveReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"

    if not is_valid_session_id(req.session_id):
        raise HTTPException(status_code=400, detail="session_id 格式非法")

    # 内容长度防护
    if req.title and len(req.title) > MAX_TITLE_LEN:
        raise HTTPException(status_code=400, detail="标题过长")
    if len(req.messages_json) > MAX_MESSAGE_JSON_LEN:
        raise HTTPException(status_code=400, detail="消息内容过大")

    sess = get_session_by_id(db, req.session_id)
    if sess:
        _ = get_current_user_and_check_team(sess.team_id, current_user, db)
        check_session_owner(sess, current_user)
        sess = update_session_messages(db, req.session_id, req.messages_json, req.title)
    else:
        # 新建会话：不再依赖前端传 team_id，直接使用当前用户 team_id
        team_id = current_user.team_id
        _ = get_current_user_and_check_team(team_id, current_user, db)
        uid = current_user.user_id
        sess = create_chat_session(
            db=db,
            session_id=req.session_id,
            team_id=team_id,
            ask_user_id=uid,
            title=req.title or "新对话",
            messages=req.messages_json
        )
    return {"ok": True, "session_id": sess.session_id}


@router.get("/{session_id}")
@limiter.limit("120/minute")
def session_get(
    request: Request,
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"

    if not is_valid_session_id(session_id):
        raise HTTPException(status_code=400, detail="session_id 格式非法")

    sess = get_session_by_id(db, session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="会话不存在")

    _ = get_current_user_and_check_team(sess.team_id, current_user, db)
    check_session_owner(sess, current_user)

    return {
        "session_id": sess.session_id,
        "team_id": sess.team_id,
        "ask_user_id": sess.ask_user_id,
        "title": sess.title,
        "messages": sess.messages,
        "update_time": sess.update_time
    }


@router.delete("/{session_id}")
@limiter.limit("60/minute")
def session_del(
    request: Request,
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"

    if not is_valid_session_id(session_id):
        raise HTTPException(status_code=400, detail="session_id 格式非法")

    sess = get_session_by_id(db, session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="会话不存在")

    _ = get_current_user_and_check_team(sess.team_id, current_user, db)
    check_session_owner(sess, current_user)

    delete_session_soft(db, session_id)
    return {"ok": True, "session_id": session_id, "msg": "会话已软删除"}
