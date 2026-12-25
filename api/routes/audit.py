import io
import csv
from typing import Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from config.constants import UserRole, AuditStatus
from config.settings import settings
from db.base import get_db
from db.crud import (
    count_audit_records, get_audit_by_id,
    audit_pass_or_reject, list_audit_records, parse_audit_retrieval_context,
    is_team_auditor
)
from db.models import AuditRecord, User
from middleware.auth_middleware import get_current_user, get_current_team_member
from middleware.limiter import limiter
from schemas.audit_schema import AuditApprove
from utils.logger import logger

router = APIRouter(prefix="/audit", tags=["audit"])


def check_audit_permission(db: Session, team_id: str, user_id: str):
    member = get_current_team_member(db, user_id, team_id)
    if member.role == UserRole.TEAM_ADMIN.value:
        return
    if is_team_auditor(db, team_id, user_id):
        return
    raise HTTPException(status_code=403, detail="您不是该团队的审核人，无法审核")


@router.get("/list_pending")
@limiter.limit(settings.RATE_LIMIT_RETRY)
def audit_list_pending(
    request: Request,
    team_id: str,
    page: int = 1,
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    check_audit_permission(db, team_id, current_user.user_id)

    # 入参保护
    if limit > 100:
        limit = 100
    if page < 1:
        page = 1

    offset = (page - 1) * limit
    records = list_audit_records(db, team_id, status=AuditStatus.PENDING.value, limit=limit, offset=offset)

    out = []
    for r in records:
        ctx = parse_audit_retrieval_context(r)
        out.append({
            "audit_id": r.audit_id,
            "ask_user_id": r.ask_user_id,
            "question": r.question,
            "answer_draft": r.answer_draft,
            "retrieval_context": ctx,
            "status": r.status,
            "create_time": r.create_time
        })
    return {
        "ok": True,
        "team_id": team_id,
        "page": page,
        "limit": limit,
        "list": out
    }


@router.get("/list_all")
@limiter.limit(settings.RATE_LIMIT_RETRY)
def audit_list_all(
    request: Request,
    team_id: str,
    page: int = 1,
    limit: int = 20,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    member = get_current_team_member(db, current_user, team_id)
    is_privileged = (
        member.role == UserRole.TEAM_ADMIN.value
        or is_team_auditor(db, team_id, current_user.user_id)
    )

    valid_status_set = {e.value for e in AuditStatus}
    if status is not None and status not in valid_status_set:
        raise HTTPException(status_code=400, detail=f"status 可选值：{valid_status_set}")

    if limit > 100:
        limit = 100
    if page < 1:
        page = 1
    offset = (page - 1) * limit

    if not is_privileged:
        q = db.query(AuditRecord).filter(
            AuditRecord.team_id == team_id,
            AuditRecord.ask_user_id == current_user.user_id
        )
        if status is not None:
            q = q.filter(AuditRecord.status == status)
        total = q.count()
        records = q.order_by(AuditRecord.create_time.desc())\
            .offset(offset)\
            .limit(limit)\
            .all()
    else:
        total = count_audit_records(db, team_id, status=status)
        records = list_audit_records(db, team_id, status=status, limit=limit, offset=offset)

    out = []
    for r in records:
        ctx = parse_audit_retrieval_context(r)
        out.append({
            "audit_id": r.audit_id,
            "ask_user_id": r.ask_user_id,
            "question": r.question,
            "answer_draft": r.answer_draft,
            "retrieval_context": ctx,
            "status": r.status,
            "audit_comment": r.audit_comment,
            "auditor_user_id": r.auditor_user_id,
            "audited_at": r.audited_at,
            "create_time": r.create_time
        })

    return {
        "ok": True,
        "team_id": team_id,
        "page": page,
        "limit": limit,
        "total": total,
        "list": out
    }


@router.get("/export_csv")
@limiter.limit("3/minute")
def export_audit_csv(
    request: Request,
    team_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    check_audit_permission(db, team_id, current_user.user_id)

    max_export = 2000
    recs = list_audit_records(db, team_id, status=None, limit=max_export)

    output = io.StringIO()
    writer = csv.writer(output)
    header = [
        "audit_id", "team_id", "ask_user_id", "question", "answer_draft",
        "retrieval_context", "status", "auditor_user_id", "audit_comment",
        "create_time", "audited_at"
    ]
    writer.writerow(header)
    for r in recs:
        ctx_list = parse_audit_retrieval_context(r)
        ctx_str = "\n".join([f"{x.get('doc_name','')}: {x.get('content','')}" for x in ctx_list])
        writer.writerow([
            r.audit_id,
            r.team_id,
            r.ask_user_id,
            r.question,
            r.answer_draft,
            ctx_str,
            r.status,
            r.auditor_user_id or "",
            r.audit_comment or "",
            r.create_time.isoformat() if r.create_time else "",
            r.audited_at.isoformat() if r.audited_at else ""
        ])
    output.seek(0)
    fn = f"audit_{team_id}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{fn}"'}
    )


@router.post("/approve")
@limiter.limit(settings.RATE_LIMIT_RETRY)
def audit_approve(
    request: Request,
    req: AuditApprove,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    rec = get_audit_by_id(db, req.audit_id)
    if not rec:
        raise HTTPException(status_code=404, detail="审核记录不存在")

    check_audit_permission(db, rec.team_id, current_user.user_id)

    if rec.status != AuditStatus.PENDING.value:
        logger.warning("重复审核攻击尝试 user=%s audit_id=%s", current_user.user_id, req.audit_id)
        raise HTTPException(status_code=400, detail="该记录已经审核过了")

    updated = audit_pass_or_reject(
        db=db,
        audit_id=req.audit_id,
        pass_flag=req.pass_flag,
        audit_comment=req.audit_comment,
        auditor_user_id=current_user.user_id
    )

    return {
        "ok": True,
        "audit_id": req.audit_id,
        "new_status": updated.status,
        "auditor": current_user.user_id,
        "audit_comment": req.audit_comment
    }


@router.get("/{audit_id}")
@limiter.limit(settings.RATE_LIMIT_RETRY)
def get_audit_detail(
    request: Request,
    audit_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    rec = get_audit_by_id(db, audit_id)
    if not rec:
        raise HTTPException(status_code=404, detail="审核记录不存在")

    member = get_current_team_member(db, current_user, rec.team_id)
    is_privileged = (
        member.role == UserRole.TEAM_ADMIN.value
        or is_team_auditor(db, rec.team_id, current_user.user_id)
    )

    if not is_privileged and rec.ask_user_id != current_user.user_id:
        logger.warning("越权查看审核记录 user=%s audit_id=%s", current_user.user_id, audit_id)
        raise HTTPException(status_code=403, detail="无权查看他人的审核记录")

    resp = {
        "audit_id": rec.audit_id,
        "status": rec.status,
        "audit_comment": rec.audit_comment,
        "auditor_user_id": rec.auditor_user_id,
        "audited_at": rec.audited_at
    }

    if rec.status == AuditStatus.PASS.value or is_privileged:
        resp["answer_draft"] = rec.answer_draft

    return resp
