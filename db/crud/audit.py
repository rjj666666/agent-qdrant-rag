from __future__ import annotations
from datetime import datetime
import json
import uuid
from sqlalchemy.orm import Session
from sqlalchemy import and_
from config.constants import AuditStatus
from db.models import AuditRecord
from db.crud.common import AUDIT_STATUS
from utils.logger import logger

def create_audit_record(
    db: Session,
    team_id: str,
    ask_user_id: str,
    question: str,
    answer_draft: str,
    retrieval_context: list
) -> AuditRecord:
    audit_id = str(uuid.uuid4())
    rc_json_str = json.dumps(retrieval_context, ensure_ascii=False)
    rec = AuditRecord(
        audit_id=audit_id,
        team_id=team_id,
        ask_user_id=ask_user_id,
        question=question,
        answer_draft=answer_draft,
        retrieval_context=rc_json_str,
        status=AuditStatus.PENDING
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    logger.info(f"new audit pending {audit_id} team={team_id}")
    return rec

def parse_audit_retrieval_context(record: AuditRecord):
    if not record.retrieval_context:
        return []
    try:
        return json.loads(record.retrieval_context)
    except Exception:
        logger.warning(f"audit {record.audit_id} retrieval_context json解析失败")
        return []

def get_audit_by_id(db: Session, audit_id: str) -> AuditRecord | None:
    return db.query(AuditRecord).filter(AuditRecord.audit_id == audit_id).first()

def audit_pass_or_reject(db: Session, audit_id: str, pass_flag: bool, audit_comment: str, auditor_user_id: str):
    rec = get_audit_by_id(db, audit_id)
    if not rec:
        return None
    if rec.status != AuditStatus.PENDING:
        raise ValueError("该记录已经审核完成，不可重复审核")
    rec.status = AuditStatus.PASS if pass_flag else AuditStatus.REJECT
    rec.audit_comment = audit_comment
    rec.auditor_user_id = auditor_user_id
    rec.audited_at = datetime.utcnow()
    db.commit()
    db.refresh(rec)
    return rec

def list_audit_records(db: Session, team_id: str, status: str = None, limit: int = 100, offset: int = 0):
    q = db.query(AuditRecord).filter(AuditRecord.team_id == team_id)
    if status is not None:
        if status not in AUDIT_STATUS:
            raise ValueError(f"audit status 只能是 {AUDIT_STATUS}")
        q = q.filter(AuditRecord.status == status)
    return q.order_by(AuditRecord.create_time.desc())\
        .offset(offset)\
        .limit(limit)\
        .all()

def count_audit_records(db: Session, team_id: str, status: str = None):
    q = db.query(AuditRecord).filter(AuditRecord.team_id == team_id)
    if status is not None:
        if status not in AUDIT_STATUS:
            raise ValueError(f"audit status 只能是 {AUDIT_STATUS}")
        q = q.filter(AuditRecord.status == status)
    return q.count()
