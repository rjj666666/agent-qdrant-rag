from __future__ import annotations
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_
from datetime import datetime
from config.constants import KnowledgeType, DocAuditStatus, TeamStatus
from db.models import Document, DocAuditLog, User
from db.crud.team import get_team_by_id
from utils.logger import logger

def create_document(
    db: Session,
    doc_id: str,
    kb_id: str,
    knowledge_type: str,
    team_id: str | None,
    owner_user_id: str,
    file_name: str,
    file_type: str,
    file_path: str,
    file_md5: str,
    chunk_count: int | None = None,
    doc_audit_status: str = DocAuditStatus.PENDING,
    vector_sync_status: str = "pending",
    vector_sync_msg: str | None = None,
) -> Document:
    if knowledge_type == KnowledgeType.TEAM:
        if not team_id:
            raise ValueError("团队知识库必须提供 team_id")
        team = get_team_by_id(db, team_id)
        if not team or team.status != TeamStatus.ENABLE:
            raise ValueError("团队不存在/禁用，不能上传文档")
    doc = Document(
        doc_id=doc_id,
        kb_id=kb_id,
        knowledge_type=knowledge_type,
        team_id=team_id,
        owner_user_id=owner_user_id,
        file_name=file_name,
        file_type=file_type,
        file_path=file_path,
        file_md5=file_md5,
        chunk_count=chunk_count,
        doc_audit_status=doc_audit_status,
        vector_sync_status=vector_sync_status,
        vector_sync_msg=vector_sync_msg,
        is_deleted=False
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    logger.info(f"create doc {doc_id} type={knowledge_type} team={team_id} owner={owner_user_id}")
    return doc

def get_doc_by_id(db: Session, doc_id: str) -> Document | None:
    return db.query(Document).filter(and_(Document.doc_id == doc_id, Document.is_deleted == False)).first()

def get_doc_by_id_include_deleted(db: Session, doc_id: str) -> Document | None:
    return db.query(Document).filter(Document.doc_id == doc_id).first()


def list_docs_by_team(db: Session, team_id: str, limit: int = 200):
    return db.query(Document)\
        .filter(and_(Document.team_id == team_id, Document.is_deleted == False))\
        .order_by(Document.create_time.desc())\
        .limit(limit).all()

def list_accessible_docs(
    db: Session,
    current_user: User,
    team_id: str | None,
    kb_id: str | None = None,
    limit: int = 200
):
    uid = current_user.user_id
    q = db.query(Document).filter(Document.is_deleted == False)
    cond_personal = and_(
        Document.knowledge_type == KnowledgeType.PERSONAL,
        Document.owner_user_id == uid
    )
    cond_team = and_(
        Document.knowledge_type == KnowledgeType.TEAM,
        Document.team_id == team_id,
        Document.doc_audit_status == DocAuditStatus.PASS
    )
    q = q.filter(or_(cond_personal, cond_team))

    # 新增：按知识库过滤
    if kb_id is not None:
        q = q.filter(Document.kb_id == kb_id)

    return q.order_by(Document.create_time.desc()).limit(limit).all()


def list_pending_team_docs(db: Session, team_id: str, limit: int = 200):
    return db.query(Document)\
        .filter(and_(
            Document.knowledge_type == KnowledgeType.TEAM,
            Document.team_id == team_id,
            Document.doc_audit_status == DocAuditStatus.PENDING,
            Document.is_deleted == False
        ))\
        .order_by(Document.create_time.desc())\
        .limit(limit).all()

def create_doc_audit_log(
    db: Session,
    doc_id: str,
    team_id: str | None,
    knowledge_type: str,
    owner_user_id: str,
    auditor_user_id: str,
    action: str,
    comment: str | None = None
):
    log = DocAuditLog(
        doc_id=doc_id,
        team_id=team_id,
        knowledge_type=knowledge_type,
        owner_user_id=owner_user_id,
        auditor_user_id=auditor_user_id,
        action=action,
        comment=comment,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    logger.info(f"doc audit log saved: doc={doc_id}, action={action}")
    return log

def audit_team_document(
    db: Session,
    doc_id: str,
    pass_flag: bool,
    audit_comment: str,
    auditor_user_id: str
) -> Document | None:
    doc = get_doc_by_id(db, doc_id)
    if not doc:
        return None
    if doc.knowledge_type != KnowledgeType.TEAM:
        raise ValueError("仅团队文档支持审核")
    if doc.doc_audit_status != DocAuditStatus.PENDING:
        raise ValueError("该文档已经审核完成")

    if pass_flag:
        doc.doc_audit_status = DocAuditStatus.PASS
        action = "pass"
    else:
        doc.doc_audit_status = DocAuditStatus.REJECT
        action = "reject"
    doc.doc_audit_comment = audit_comment
    doc.auditor_user_id = auditor_user_id
    doc.doc_audited_at = datetime.utcnow()
    create_doc_audit_log(
        db=db,
        doc_id=doc.doc_id,
        team_id=doc.team_id,
        knowledge_type=doc.knowledge_type,
        owner_user_id=doc.owner_user_id,
        auditor_user_id=auditor_user_id,
        action=action,
        comment=audit_comment
    )
    db.commit()
    db.refresh(doc)
    logger.info(f"doc audit {doc_id} pass={pass_flag} auditor={auditor_user_id}")
    return doc

def delete_doc_with_vector_clean(db: Session, doc_id: str, qdrant_delete_func, knowledge_type: str, team_id: str | None, owner_user_id: str):
    doc = get_doc_by_id(db, doc_id)
    if not doc:
        return None
    doc.is_deleted = True
    logger.info(f"soft delete doc record {doc_id}")
    if qdrant_delete_func is not None:
        try:
            qdrant_delete_func(doc_id, knowledge_type, team_id, owner_user_id)
            logger.info(f"success delete vector for doc {doc_id}")
        except Exception as e:
            logger.error(f"Qdrant向量删除失败 doc={doc_id}, err={str(e)}")
    return doc



def update_doc_vector_sync_status(
    db: Session,
    doc_id: str,
    vector_sync_status: str,
    vector_sync_msg: str | None = None,
    chunk_count: int | None = None,
    vector_synced_at: datetime | None = None
) -> Document | None:
    doc = get_doc_by_id(db, doc_id)
    if not doc:
        return None
    doc.vector_sync_status = vector_sync_status
    if vector_sync_msg is not None:
        doc.vector_sync_msg = vector_sync_msg
    if chunk_count is not None:
        doc.chunk_count = chunk_count
    if vector_synced_at is not None:
        doc.vector_synced_at = vector_synced_at
    db.commit()
    db.refresh(doc)
    logger.info(f"doc {doc_id} vector sync -> {vector_sync_status}")
    return doc

def update_doc_vector_clean_status(
    db: Session,
    doc_id: str,
    vector_clean_status: str,
    vector_clean_msg: str | None = None,
    vector_clean_task_id: str | None = None
) -> Document | None:
    doc = db.query(Document).filter(Document.doc_id == doc_id).first()
    if not doc:
        return None
    doc.vector_clean_status = vector_clean_status
    if vector_clean_msg is not None:
        doc.vector_clean_msg = vector_clean_msg
    if vector_clean_task_id is not None:
        doc.vector_clean_task_id = vector_clean_task_id
    db.commit()
    db.refresh(doc)
    logger.info(f"doc {doc_id} vector clean -> {vector_clean_status}")
    return doc

def list_deleted_docs_ready_for_file_clean(db: Session, limit: int = 500):
    return db.query(Document)\
        .filter(and_(
            Document.is_deleted == True,
            Document.vector_clean_status == "done"
        ))\
        .order_by(Document.create_time)\
        .limit(limit).all()

def list_doc_audit_logs(db: Session, team_id: str, limit: int = 200, offset: int = 0):
    return db.query(DocAuditLog)\
        .filter(DocAuditLog.team_id == team_id)\
        .order_by(DocAuditLog.create_time.desc())\
        .offset(offset)\
        .limit(limit)\
        .all()

def existing_doc_ids(db: Session, doc_id_list: list[str]) -> set[str]:
    if not doc_id_list:
        return set()
    rows = db.query(Document.doc_id).filter(
        Document.doc_id.in_(doc_id_list),
        Document.is_deleted == False
    ).all()
    return {r.doc_id for r in rows}

def existing_doc_ids_personal(db: Session, doc_id_list: list[str], kb_id: str, owner_user_id: str) -> set[str]:
    if not doc_id_list:
        return set()
    rows = db.query(Document.doc_id).filter(
        Document.doc_id.in_(doc_id_list),
        Document.is_deleted == False,
        Document.kb_id == kb_id,
        Document.owner_user_id == owner_user_id
    ).all()
    return {r.doc_id for r in rows}


def existing_doc_ids_team_approved(db: Session, doc_id_list: list[str]) -> set[str]:
    """团队知识库：未删除 + 审核通过"""
    if not doc_id_list:
        return set()
    rows = db.query(Document.doc_id).filter(
        Document.doc_id.in_(doc_id_list),
        Document.is_deleted == False,
        Document.doc_audit_status == DocAuditStatus.PASS
    ).all()
    return {r.doc_id for r in rows}
