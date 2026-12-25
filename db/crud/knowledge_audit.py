from datetime import datetime, timezone
from sqlalchemy.orm import Session
from config.constants import KBAuditStatus
from db.models import KnowledgeBase, KBAuditLog
from utils.logger import logger


def kb_audit_action(db: Session, kb_id: str, pass_flag: bool, auditor_user_id: str, audit_comment: str | None = None):
    kb = db.query(KnowledgeBase).filter(
        KnowledgeBase.kb_id == kb_id,
        KnowledgeBase.is_deleted == False
    ).first()
    if not kb:
        raise ValueError("知识库不存在")
    if kb.kb_audit_status != KBAuditStatus.PENDING.value:
        raise ValueError("该知识库不在待审核状态")

    if pass_flag:
        kb.kb_audit_status = KBAuditStatus.PASS.value
    else:
        kb.kb_audit_status = KBAuditStatus.REJECT.value

    log = KBAuditLog(
        kb_id=kb_id,
        auditor_user_id=auditor_user_id,
        pass_flag=pass_flag,
        audit_comment=audit_comment,
        audit_time=datetime.now(timezone.utc)
    )
    db.add(log)
    db.commit()
    db.refresh(kb)
    logger.info(f"audit team kb {kb_id}, result={kb.kb_audit_status}, auditor={auditor_user_id}")
    return kb
