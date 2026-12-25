from datetime import datetime, timezone
from sqlalchemy.orm import Session
from config.constants import KnowledgeType, KBAuditStatus
from db.models import KBCollect, KBLike, KnowledgeBase, TeamMembership
from utils.logger import logger


def list_public_kb_plaza(db: Session, limit: int = 20, offset: int = 0):
    return (
        db.query(KnowledgeBase)
        .filter(
            KnowledgeBase.visibility == "public",
            KnowledgeBase.kb_audit_status == KBAuditStatus.PASS.value,
            KnowledgeBase.is_deleted == False,
            KnowledgeBase.merged_into_kb_id.is_(None)
        )
        .order_by(KnowledgeBase.like_count.desc(), KnowledgeBase.create_time.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def toggle_kb_like(db: Session, kb_id: str, user_id: str) -> bool:
    kb = db.query(KnowledgeBase).filter(
        KnowledgeBase.kb_id == kb_id,
        KnowledgeBase.is_deleted == False
    ).first()
    if not kb:
        raise ValueError("知识库不存在")
    existing = db.query(KBLike).filter(KBLike.kb_id == kb_id, KBLike.user_id == user_id).first()
    if existing:
        db.delete(existing)
        kb.like_count = max(0, kb.like_count - 1)
        db.commit()
        return False
    like = KBLike(kb_id=kb_id, user_id=user_id)
    db.add(like)
    kb.like_count += 1
    db.commit()
    return True


def toggle_kb_collect(db: Session, kb_id: str, user_id: str) -> bool:
    kb = db.query(KnowledgeBase).filter(
        KnowledgeBase.kb_id == kb_id,
        KnowledgeBase.is_deleted == False
    ).first()
    if not kb:
        raise ValueError("知识库不存在")
    existing = db.query(KBCollect).filter(KBCollect.kb_id == kb_id, KBCollect.user_id == user_id).first()
    if existing:
        db.delete(existing)
        kb.collect_count = max(0, kb.collect_count - 1)
        db.commit()
        return False
    collect = KBCollect(kb_id=kb_id, user_id=user_id)
    db.add(collect)
    kb.collect_count += 1
    db.commit()
    return True


def get_user_kb_like_status(db: Session, kb_id: str, user_id: str):
    liked = db.query(KBLike).filter(KBLike.kb_id == kb_id, KBLike.user_id == user_id).first() is not None
    collected = db.query(KBCollect).filter(KBCollect.kb_id == kb_id, KBCollect.user_id == user_id).first() is not None
    return {"liked": liked, "collected": collected}


def list_user_collected_kb(db: Session, user_id: str):
    return (
        db.query(KnowledgeBase)
        .join(KBCollect, KBCollect.kb_id == KnowledgeBase.kb_id)
        .filter(
            KBCollect.user_id == user_id,
            KnowledgeBase.is_deleted == False,
            KnowledgeBase.merged_into_kb_id.is_(None)
        )
        .order_by(KnowledgeBase.create_time.desc())
        .all()
    )


def get_public_kb_detail_for_plaza(db: Session, kb_id: str):
    return (
        db.query(KnowledgeBase)
        .filter(
            KnowledgeBase.kb_id == kb_id,
            KnowledgeBase.visibility == "public",
            KnowledgeBase.kb_audit_status == KBAuditStatus.PASS.value,
            KnowledgeBase.is_deleted == False,
            KnowledgeBase.merged_into_kb_id.is_(None)
        )
        .first()
    )


def check_kb_chat_permission(db: Session, kb_id: str, user_id: str):
    kb = db.query(KnowledgeBase).filter(
        KnowledgeBase.kb_id == kb_id,
        KnowledgeBase.is_deleted == False,
        KnowledgeBase.merged_into_kb_id.is_(None),
        KnowledgeBase.kb_audit_status == KBAuditStatus.PASS.value
    ).first()
    if not kb:
        return False, None

    if kb.knowledge_type == KnowledgeType.PERSONAL.value:
        ok = kb.owner_user_id == user_id
        return ok, kb

    if kb.knowledge_type == KnowledgeType.TEAM.value:
        membership = db.query(TeamMembership).filter(
            TeamMembership.team_id == kb.team_id,
            TeamMembership.user_id == user_id,
            TeamMembership.is_active == True
        ).first()
        return membership is not None, kb

    return False, None
