from fastapi import APIRouter, Depends, HTTPException, Request, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel

from db.base import get_db
from db.crud import  get_kb_by_id
from db.crud.knowledge_plaza import (
    check_kb_chat_permission, get_public_kb_detail_for_plaza, list_public_kb_plaza, toggle_kb_like, toggle_kb_collect,
    get_user_kb_like_status, list_user_collected_kb
)
from db.models import User
from middleware.auth_middleware import get_current_user
from middleware.limiter import limiter

router = APIRouter(prefix="/kb-plaza", tags=["kb-plaza"])


class ToggleLikeReq(BaseModel):
    kb_id: str


class ToggleCollectReq(BaseModel):
    kb_id: str


@router.get("/list")
@limiter.limit("30/minute")
def plaza_list(
    request: Request,
    db: Session = Depends(get_db),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User | None = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}" if current_user else f"ip:{request.client.host}"
    items = list_public_kb_plaza(db, limit=limit, offset=offset)
    result = []
    for kb in items:
        status = None
        if current_user:
            status = get_user_kb_like_status(db, kb.kb_id, current_user.user_id)
        result.append({
            "kb_id": kb.kb_id,
            "name": kb.name,
            "description": kb.description,
            "visibility": kb.visibility,
            "like_count": kb.like_count,
            "collect_count": kb.collect_count,
            "owner_user_id": kb.owner_user_id,
            "create_time": kb.create_time,
            "user_action": status
        })
    return {"list": result}


@router.post("/like")
@limiter.limit("10/minute")
def like_kb(
    request: Request,
    body: ToggleLikeReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    try:
        is_liked = toggle_kb_like(db, body.kb_id, current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "kb_id": body.kb_id, "liked": is_liked}


@router.post("/collect")
@limiter.limit("10/minute")
def collect_kb(
    request: Request,
    body: ToggleCollectReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    try:
        is_collected = toggle_kb_collect(db, body.kb_id, current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "kb_id": body.kb_id, "collected": is_collected}


@router.get("/my-collect")
@limiter.limit("30/minute")
def my_collect(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    items = list_user_collected_kb(db, current_user.user_id)
    return {
        "list": [
            {
                "kb_id": kb.kb_id,
                "name": kb.name,
                "description": kb.description,
                "visibility": kb.visibility,
                "like_count": kb.like_count,
                "collect_count": kb.collect_count,
                "owner_user_id": kb.owner_user_id,
                "create_time": kb.create_time
            }
            for kb in items
        ]
    }


@router.get("/detail/{kb_id}")
@limiter.limit("20/minute")
def plaza_detail(
    request: Request,
    kb_id: str,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}" if current_user else f"ip:{request.client.host}"
    kb = get_public_kb_detail_for_plaza(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在或不对外公开")

    user_action = None
    if current_user:
        user_action = get_user_kb_like_status(db, kb.kb_id, current_user.user_id)

    return {
        "kb_id": kb.kb_id,
        "name": kb.name,
        "description": kb.description,
        "knowledge_type": kb.knowledge_type,
        "team_id": kb.team_id,
        "owner_user_id": kb.owner_user_id,
        "visibility": kb.visibility,
        "like_count": kb.like_count,
        "collect_count": kb.collect_count,
        "create_time": kb.create_time,
        "user_action": user_action
    }


@router.post("/check-chat-access")
@limiter.limit("30/minute")
def check_chat_access(
    request: Request,
    kb_id: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """前端点「进入问答」前先校验，返回是否允许进入"""
    request.state.limiter_key = f"user:{current_user.user_id}"
    allow, kb = check_kb_chat_permission(db, kb_id, current_user.user_id)
    if not allow:
        raise HTTPException(status_code=403, detail="无权限使用该知识库问答")
    return {
        "ok": True,
        "kb_id": kb.kb_id,
        "knowledge_type": kb.knowledge_type,
        "team_id": kb.team_id
    }
