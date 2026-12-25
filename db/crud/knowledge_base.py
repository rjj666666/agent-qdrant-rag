from datetime import datetime, timezone
import json
from sqlalchemy.orm import Session
from sqlalchemy import and_
from config.constants import KnowledgeType, KBAuditStatus
from db.models import KBMergeSnapshot, KnowledgeBase, Document, TeamMembership
from utils.logger import logger



def create_kb(
    db: Session,
    owner_user_id: str,
    name: str,
    description: str | None,
    knowledge_type: KnowledgeType,
    team_id: str | None
):
    if knowledge_type == KnowledgeType.PERSONAL and team_id is not None:
        raise ValueError("个人知识库不能传入 team_id")
    if knowledge_type == KnowledgeType.TEAM and team_id is None:
        raise ValueError("团队知识库必须传入 team_id")

    audit_status = KBAuditStatus.PASS.value if knowledge_type == KnowledgeType.PERSONAL else KBAuditStatus.PENDING.value
    kb = KnowledgeBase(
        name=name,
        description=description,
        knowledge_type=knowledge_type.value,
        team_id=team_id,
        owner_user_id=owner_user_id,
        visibility="private",
        kb_audit_status=audit_status,
        like_count=0,
        collect_count=0,
        is_deleted=False
    )
    db.add(kb)
    db.commit()
    db.refresh(kb)
    return kb


def list_user_personal_kb(db: Session, user_id: str):
    return (
        db.query(KnowledgeBase)
        .filter(
            KnowledgeBase.owner_user_id == user_id,
            KnowledgeBase.knowledge_type == KnowledgeType.PERSONAL.value,
            KnowledgeBase.is_deleted == False
        )
        .order_by(KnowledgeBase.create_time)
        .all()
    )


def has_personal_knowledge_base(db: Session, user_id: str) -> bool:
    return (
        db.query(KnowledgeBase)
        .filter(
            KnowledgeBase.owner_user_id == user_id,
            KnowledgeBase.knowledge_type == KnowledgeType.PERSONAL.value,
            KnowledgeBase.is_deleted == False
        )
        .first()
        is not None
    )


def create_team_kb_with_audit(
    db: Session,
    team_id: str,
    owner_user_id: str,
    name: str,
    description: str | None,
    is_admin: bool
):
    audit_status = KBAuditStatus.PASS.value if is_admin else KBAuditStatus.PENDING.value
    kb = KnowledgeBase(
        name=name,
        description=description,
        knowledge_type=KnowledgeType.TEAM.value,
        team_id=team_id,
        owner_user_id=owner_user_id,
        kb_audit_status=audit_status,
        visibility="private",
        like_count=0,
        collect_count=0,
        is_deleted=False
    )
    db.add(kb)
    db.commit()
    db.refresh(kb)
    logger.info(f"create team kb {kb.kb_id}, kb_audit_status={audit_status}")
    return kb


def list_team_kb_available(db: Session, team_id: str):
    return (
        db.query(KnowledgeBase)
        .filter(
            KnowledgeBase.team_id == team_id,
            KnowledgeBase.knowledge_type == KnowledgeType.TEAM.value,
            KnowledgeBase.kb_audit_status == KBAuditStatus.PASS.value,
            KnowledgeBase.is_deleted == False
        )
        .order_by(KnowledgeBase.create_time)
        .all()
    )


def list_team_kb_pending(db: Session, team_id: str):
    return (
        db.query(KnowledgeBase)
        .filter(
            KnowledgeBase.team_id == team_id,
            KnowledgeBase.knowledge_type == KnowledgeType.TEAM.value,
            KnowledgeBase.kb_audit_status == KBAuditStatus.PENDING.value,
            KnowledgeBase.is_deleted == False
        )
        .order_by(KnowledgeBase.create_time)
        .all()
    )


def get_kb_by_id(db: Session, kb_id: str):
    return db.query(KnowledgeBase).filter(
        KnowledgeBase.kb_id == kb_id,
        KnowledgeBase.is_deleted == False
    ).first()


def update_kb_name(db: Session, kb: KnowledgeBase, new_name: str):
    kb.name = new_name
    db.commit()
    db.refresh(kb)
    return kb


def update_kb_visibility(db: Session, kb: KnowledgeBase, visibility: str):
    kb.visibility = visibility
    db.commit()
    db.refresh(kb)
    return kb


def soft_delete_kb(db: Session, kb: KnowledgeBase):
    kb.is_deleted = True
    db.commit()
    db.refresh(kb)
    return kb


def merge_kb(db: Session, source_kb_id: str, target_kb_id: str):
    source = get_kb_by_id(db, source_kb_id)
    target = get_kb_by_id(db, target_kb_id)
    if not source or not target:
        raise ValueError("知识库不存在")
    if source.knowledge_type != target.knowledge_type:
        raise ValueError("只能合并同类型知识库（团队 ↔ 团队 / 个人 ↔ 个人）")
    if source.merged_into_kb_id:
        raise ValueError("源知识库已经合并过")
    if source.kb_id == target.kb_id:
        raise ValueError("不能合并到自身")

    docs = (
        db.query(Document)
        .filter(Document.kb_id == source_kb_id, Document.is_deleted == False)
        .all()
    )
    doc_ids = [d.doc_id for d in docs]

    db.query(Document).filter(
        Document.kb_id == source_kb_id,
        Document.is_deleted == False
    ).update({"kb_id": target_kb_id})

    snapshot = KBMergeSnapshot(
        source_kb_id=source_kb_id,
        target_kb_id=target_kb_id,
        doc_ids_json=json.dumps(doc_ids, ensure_ascii=False)
    )
    db.add(snapshot)

    source.merged_into_kb_id = target.kb_id
    source.merged_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(source)
    return source, target


def undo_merge_kb(db: Session, source_kb_id: str):
    source = get_kb_by_id(db, source_kb_id)
    if not source or not source.merged_into_kb_id:
        raise ValueError("该知识库没有合并记录，无法撤销")
    target = get_kb_by_id(db, source.merged_into_kb_id)
    if not target:
        raise ValueError("目标知识库已不存在")

    snapshot = (
        db.query(KBMergeSnapshot)
        .filter(KBMergeSnapshot.source_kb_id == source_kb_id)
        .order_by(KBMergeSnapshot.merged_at.desc())
        .first()
    )
    if not snapshot:
        raise ValueError("找不到合并快照记录，无法精准回滚")

    doc_ids = json.loads(snapshot.doc_ids_json)
    if doc_ids:
        db.query(Document).filter(
            Document.doc_id.in_(doc_ids),
            Document.is_deleted == False
        ).update({"kb_id": source_kb_id})

    source.merged_into_kb_id = None
    source.merged_at = None
    db.commit()
    db.refresh(source)
    return source

def get_user_kbs(db: Session, user_id: str):
    # 个人知识库
    personal_kbs = list_user_personal_kb(db, user_id)

    # 用户所在团队
    team_ids = (
        db.query(TeamMembership.team_id)
        .filter(TeamMembership.user_id == user_id)
        .distinct()
        .all()
    )
    team_id_list = [row.team_id for row in team_ids]

    team_kbs = []
    for tid in team_id_list:
        team_kbs.extend(list_team_kb_available(db, tid))

    return personal_kbs + team_kbs

def check_user_can_access_kb(db: Session, kb_id: str, user_id: str) -> bool:
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        return False

    # 个人知识库：所有者本人
    if kb.knowledge_type == KnowledgeType.PERSONAL.value:
        return kb.owner_user_id == user_id

    # 团队知识库：审核通过 + 用户是该团队活跃成员
    if kb.knowledge_type == KnowledgeType.TEAM.value:
        if kb.kb_audit_status != KBAuditStatus.PASS.value:
            return False
        from db.crud.team import get_membership
        return get_membership(db, kb.team_id, user_id) is not None

    return False

def get_docs_by_kb_id(db: Session, kb_id: str):
    return (
        db.query(Document)
        .filter(Document.kb_id == kb_id, Document.is_deleted == False)
        .all()
    )


def soft_delete_kb(db: Session, kb: KnowledgeBase):
    from tasks.ingest_tasks import clean_kb_vector_task
    kb.is_deleted = True
    db.commit()
    db.refresh(kb)

    # 拿到这个知识库下所有文档
    doc_list = get_docs_by_kb_id(db, kb.kb_id)
    for doc in doc_list:
        # 文档本身也软删除
        doc.is_deleted = True
    db.commit()

    # 推送异步任务，批量清理向量
    doc_id_list = [d.doc_id for d in doc_list]
    if doc_id_list:
        clean_kb_vector_task.delay(
            knowledge_type=kb.knowledge_type,
            team_id=kb.team_id,
            owner_user_id=kb.owner_user_id,
            doc_ids=doc_id_list
        )
    return kb
