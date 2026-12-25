from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel

from db.base import get_db
from db.crud import (
    get_kb_by_id, list_user_personal_kb,
    list_team_kb_available, list_team_kb_pending,
    create_team_kb_with_audit, update_kb_name, update_kb_visibility,
    soft_delete_kb, merge_kb, undo_merge_kb,
    get_membership, is_team_admin
)
from db.crud.document import list_accessible_docs
from db.crud.knowledge_base import create_kb, has_personal_knowledge_base
from db.models import User
from middleware.auth_middleware import get_current_user
from middleware.limiter import limiter
from config.constants import KnowledgeType, KBAuditStatus
from tasks.clean_tasks import clean_doc_vector_task

router = APIRouter(prefix="/knowledge-base", tags=["knowledge-base"])


class CreateTeamKBReq(BaseModel):
    team_id: str
    name: str
    description: str | None = None
    visibility: str = "private"


class UpdateKBNameReq(BaseModel):
    name: str


class UpdateKBVisibilityReq(BaseModel):
    visibility: str


class MergeKBReq(BaseModel):
    source_kb_id: str
    target_kb_id: str


@router.get("/personal")
@limiter.limit("30/minute")
def list_personal_kb(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    items = list_user_personal_kb(db, current_user.user_id)
    return {
        "list": [
            {
                "kb_id": kb.kb_id,
                "name": kb.name,
                "description": kb.description,
                "visibility": kb.visibility,
                "merged_into_kb_id": kb.merged_into_kb_id,
                "like_count": kb.like_count,
                "collect_count": kb.collect_count,
                "create_time": kb.create_time
            }
            for kb in items
        ]
    }

@router.get("/personal/exist")
@limiter.limit("30/minute")
def has_personal_kb(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    return {
        "has_personal": has_personal_knowledge_base(db, current_user.user_id)
    }


class CreatePersonalKBReq(BaseModel):
    name: str
    description: str | None = None


@router.post("/personal")
@limiter.limit("10/minute")
def create_personal_kb(
    request: Request,
    body: CreatePersonalKBReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if has_personal_knowledge_base(db, current_user.user_id):
        raise HTTPException(status_code=400, detail="你已经存在个人知识库，不能重复创建")

    kb = create_kb(
        db=db,
        owner_user_id=current_user.user_id,
        name=body.name,
        description=body.description,
        knowledge_type=KnowledgeType.PERSONAL,
        team_id=None
    )
    return {
        "kb_id": kb.kb_id,
        "name": kb.name,
        "description": kb.description
    }


@router.get("/team/{team_id}")
@limiter.limit("30/minute")
def list_team_kb(
    request: Request,
    team_id: str,
    pending: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    mem = get_membership(db, team_id, current_user.user_id)
    if not mem:
        raise HTTPException(status_code=403, detail="不属于该团队")

    if pending:
        # 待审核列表：仅管理员可看
        if not is_team_admin(db, team_id, current_user.user_id):
            raise HTTPException(status_code=403, detail="仅管理员可查看待审核知识库")
        items = list_team_kb_pending(db, team_id)
    else:
        items = list_team_kb_available(db, team_id)

    return {
        "list": [
            {
                "kb_id": kb.kb_id,
                "name": kb.name,
                "description": kb.description,
                "visibility": kb.visibility,
                "kb_audit_status": kb.kb_audit_status,
                "merged_into_kb_id": kb.merged_into_kb_id,
                "like_count": kb.like_count,
                "collect_count": kb.collect_count,
                "owner_user_id": kb.owner_user_id,
                "create_time": kb.create_time
            }
            for kb in items
        ]
    }


@router.post("/team")
@limiter.limit("10/minute")
def create_team_kb(
    request: Request,
    body: CreateTeamKBReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    mem = get_membership(db, body.team_id, current_user.user_id)
    if not mem:
        raise HTTPException(status_code=403, detail="不属于该团队")

    admin = is_team_admin(db, body.team_id, current_user.user_id)
    kb = create_team_kb_with_audit(
        db=db,
        team_id=body.team_id,
        owner_user_id=current_user.user_id,
        name=body.name,
        description=body.description,
        is_admin=admin
    )
    return {
        "ok": True,
        "kb_id": kb.kb_id,
        "kb_audit_status": kb.kb_audit_status
    }


@router.patch("/{kb_id}/name")
@limiter.limit("10/minute")
def patch_kb_name(
    request: Request,
    kb_id: str,
    body: UpdateKBNameReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")

    # 权限校验
    if kb.knowledge_type == KnowledgeType.PERSONAL.value:
        if kb.owner_user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="无权修改个人知识库")
    else:
        if not is_team_admin(db, kb.team_id, current_user.user_id):
            raise HTTPException(status_code=403, detail="仅团队管理员可修改团队知识库")

    kb = update_kb_name(db, kb, body.name)
    return {"ok": True, "kb_id": kb.kb_id, "name": kb.name}


@router.patch("/{kb_id}/visibility")
@limiter.limit("10/minute")
def patch_kb_visibility(
    request: Request,
    kb_id: str,
    body: UpdateKBVisibilityReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")

    if kb.knowledge_type == KnowledgeType.PERSONAL.value:
        if kb.owner_user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="无权修改个人知识库")
    else:
        if not is_team_admin(db, kb.team_id, current_user.user_id):
            raise HTTPException(status_code=403, detail="仅团队管理员可修改团队知识库")

    kb = update_kb_visibility(db, kb, body.visibility)
    return {"ok": True, "kb_id": kb.kb_id, "visibility": kb.visibility}


@router.post("/merge")
@limiter.limit("5/minute")
def merge(
    request: Request,
    body: MergeKBReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    src = get_kb_by_id(db, body.source_kb_id)
    dst = get_kb_by_id(db, body.target_kb_id)
    if not src or not dst:
        raise HTTPException(status_code=404, detail="知识库不存在")

    # 必须同类型、同团队（团队库）
    if src.knowledge_type != dst.knowledge_type:
        raise HTTPException(status_code=400, detail="只能合并相同类型知识库")
    if src.knowledge_type == KnowledgeType.TEAM.value and src.team_id != dst.team_id:
        raise HTTPException(status_code=400, detail="不能跨团队合并")

    # 权限：个人库属主；团队库管理员
    if src.knowledge_type == KnowledgeType.PERSONAL.value:
        if src.owner_user_id != current_user.user_id or dst.owner_user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="只能合并自己的个人知识库")
    else:
        if not is_team_admin(db, src.team_id, current_user.user_id):
            raise HTTPException(status_code=403, detail="仅团队管理员可合并")

    try:
        merge_kb(db, source_kb_id=body.source_kb_id, target_kb_id=body.target_kb_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "source_kb_id": body.source_kb_id, "target_kb_id": body.target_kb_id}


@router.post("/{kb_id}/undo-merge")
@limiter.limit("5/minute")
def undo_merge(
    request: Request,
    kb_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")

    if kb.knowledge_type == KnowledgeType.PERSONAL.value:
        if kb.owner_user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="无权撤销合并")
    else:
        if not is_team_admin(db, kb.team_id, current_user.user_id):
            raise HTTPException(status_code=403, detail="仅团队管理员可撤销合并")

    try:
        undo_merge_kb(db, kb_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "kb_id": kb_id}



@router.delete("/{kb_id}")
@limiter.limit("5/minute")
def delete_kb(
    request: Request,
    kb_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")

    if kb.knowledge_type == KnowledgeType.PERSONAL.value:
        if kb.owner_user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="无权删除个人知识库")
    else:
        if not is_team_admin(db, kb.team_id, current_user.user_id):
            raise HTTPException(status_code=403, detail="仅团队管理员可删除团队知识库")

    # 取出该知识库下全部文档，下发现成的清理任务
    docs = list_accessible_docs(db, current_user, kb_id=kb_id, limit=9999)
    for doc in docs:
        clean_doc_vector_task.delay(
            doc_id=doc_id,
            kb_id=kb_id,
            owner_user_id=owner_user_id)

    # 软删除知识库本身
    soft_delete_kb(db, kb)
    return {"ok": True, "kb_id": kb_id, "message": "知识库已标记删除，文档向量后台清理中"}


@router.get("/{kb_id}")
@limiter.limit("30/minute")
def get_kb_detail(
    request: Request,
    kb_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")

    # 权限校验
    if kb.knowledge_type == KnowledgeType.PERSONAL.value:
        if kb.owner_user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="无权限访问该个人知识库")
    else:
        # 团队知识库：校验是否是团队成员
        mem = get_membership(db, kb.team_id, current_user.user_id)
        if not mem:
            raise HTTPException(status_code=403, detail="你不属于该团队")

    return {
        "kb_id": kb.kb_id,
        "name": kb.name,
        "description": kb.description,
        "knowledge_type": kb.knowledge_type,
        "team_id": kb.team_id,
        "visibility": kb.visibility,
        "kb_audit_status": kb.kb_audit_status,
        "merged_into_kb_id": kb.merged_into_kb_id,
        "like_count": kb.like_count,
        "collect_count": kb.collect_count,
        "owner_user_id": kb.owner_user_id,
        "create_time": kb.create_time
    }
