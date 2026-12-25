from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel
from datetime import datetime, timezone

from db.base import get_db
from db.crud.team import get_membership, get_team_by_id

from db.crud.knowledge_base import get_kb_by_id,  list_team_kb_pending
from db.models import User, KBAuditLog
from middleware.auth_middleware import get_current_user
from middleware.limiter import limiter
from config.constants import KBAuditStatus, KnowledgeType, TeamStatus

router = APIRouter(prefix="/kb-audit", tags=["kb-audit"])


class KBAuditActionReq(BaseModel):
    kb_id: str
    pass_flag: bool
    audit_comment: str | None = None


def is_team_auditor(team, user_id: str) -> bool:
    # 管理员默认可审核，或者在审核人名单里
    if team.owner_user_id == user_id:
        return True
    # 假设 auditor_user_ids 是 list[str]
    if hasattr(team, "auditor_user_ids") and user_id in (team.auditor_user_ids or []):
        return True
    return False


@router.post("/action")
@limiter.limit("10/minute")
def kb_audit_action(
    request: Request,
    body: KBAuditActionReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    uid = current_user.user_id

    kb = get_kb_by_id(db, body.kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")

    if kb.knowledge_type != KnowledgeType.TEAM.value:
        raise HTTPException(status_code=400, detail="仅团队知识库需要审核")

    team_id = kb.team_id
    team = get_team_by_id(db, team_id)
    if not team or team.is_deleted or team.status != TeamStatus.ENABLED:
        raise HTTPException(status_code=403, detail="团队不可用")

    mem = get_membership(db, team_id, uid)
    if not mem:
        raise HTTPException(status_code=403, detail="不属于该团队")

    if not is_team_auditor(team, uid):
        raise HTTPException(status_code=403, detail="无知识库审核权限")

    if kb.kb_audit_status != KBAuditStatus.PENDING.value:
        raise HTTPException(status_code=400, detail="该知识库不在待审核状态")

    try:
        kb = kb_audit_action(
            db=db,
            kb_id=body.kb_id,
            pass_flag=body.pass_flag,
            auditor_user_id=uid,
            audit_comment=body.audit_comment
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # 写入审核日志
    log_action = "pass" if body.pass_flag else "reject"
    audit_log = KBAuditLog(
        kb_id=kb.kb_id,
        team_id=team_id,
        auditor_user_id=uid,
        action=log_action,
        comment=body.audit_comment,
        create_time=datetime.now(timezone.utc)
    )
    db.add(audit_log)
    db.commit()
    db.refresh(kb)

    return {
        "ok": True,
        "kb_id": kb.kb_id,
        "kb_audit_status": kb.kb_audit_status
    }


@router.get("/team/{team_id}/pending-list")
@limiter.limit("30/minute")
def list_pending_kb(
    request: Request,
    team_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    uid = current_user.user_id

    team = get_team_by_id(db, team_id)
    if not team or team.is_deleted or team.status != TeamStatus.ENABLED:
        raise HTTPException(status_code=403, detail="团队不可用")

    mem = get_membership(db, team_id, uid)
    if not mem:
        raise HTTPException(status_code=403, detail="不属于该团队")

    if not is_team_auditor(team, uid):
        raise HTTPException(status_code=403, detail="无权限查看待审核列表")

    items = list_team_kb_pending(db, team_id)
    return {
        "list": [
            {
                "kb_id": kb.kb_id,
                "name": kb.name,
                "description": kb.description,
                "visibility": kb.visibility,
                "owner_user_id": kb.owner_user_id,
                "kb_audit_status": kb.kb_audit_status,
                "create_time": kb.create_time
            }
            for kb in items
        ]
    }
