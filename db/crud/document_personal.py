from __future__ import annotations
from sqlalchemy.orm import Session
from sqlalchemy import and_
from datetime import datetime
from config.constants import KnowledgeType,DocAuditStatus
from db.models import Document
from utils.logger import logger


def create_personal_document(
    db: Session,
    doc_id: str,
    kb_id: str,
    owner_user_id: str,
    file_name: str,
    file_type: str,
    file_path: str,
    file_md5: str,
    chunk_count: int | None = None,
    vector_sync_status: str = "pending",
    vector_sync_msg: str | None = None,
) -> Document:
    """只创建个人文档，固定 knowledge_type=PERSONAL、team_id=None、审核状态 PASS"""
    doc = Document(
        doc_id=doc_id,
        kb_id=kb_id,
        knowledge_type=KnowledgeType.PERSONAL,
        team_id=None,
        owner_user_id=owner_user_id,
        file_name=file_name,
        file_type=file_type,
        file_path=file_path,
        file_md5=file_md5,
        chunk_count=chunk_count,
        doc_audit_status=DocAuditStatus.PASS,# 个人库不需要审核
        vector_sync_status=vector_sync_status,
        vector_sync_msg=vector_sync_msg,
        is_deleted=False,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    logger.info(f"create personal doc {doc_id} kb={kb_id} owner={owner_user_id}")
    return doc


def get_personal_doc_by_id(db: Session, doc_id: str, owner_user_id: str | None = None) -> Document | None:
    """获取个人文档；传入 owner_user_id 时会校验归属"""
    cond = [
        Document.doc_id == doc_id,
        Document.knowledge_type == KnowledgeType.PERSONAL,
        Document.is_deleted == False,
    ]
    if owner_user_id is not None:
        cond.append(Document.owner_user_id == owner_user_id)
    return db.query(Document).filter(and_(*cond)).first()


def get_personal_doc_by_id_include_deleted(db: Session, doc_id: str) -> Document | None:
    return db.query(Document).filter(
        Document.doc_id == doc_id,
        Document.knowledge_type == KnowledgeType.PERSONAL
    ).first()


def list_personal_docs_by_kb(db: Session, kb_id: str, owner_user_id: str, limit: int = 200):
    """列出某个个人知识库下、属于该用户的文档"""
    return db.query(Document)\
        .filter(and_(
            Document.knowledge_type == KnowledgeType.PERSONAL,
            Document.kb_id == kb_id,
            Document.owner_user_id == owner_user_id,
            Document.is_deleted == False
        ))\
        .order_by(Document.create_time.desc())\
        .limit(limit).all()


def list_all_personal_docs_by_user(db: Session, owner_user_id: str, limit: int = 500):
    return db.query(Document)\
        .filter(and_(
            Document.knowledge_type == KnowledgeType.PERSONAL,
            Document.owner_user_id == owner_user_id,
            Document.is_deleted == False
        ))\
        .order_by(Document.create_time.desc())\
        .limit(limit).all()


def delete_personal_doc_with_vector_clean(
    db: Session,
    doc_id: str,
    owner_user_id: str,
    qdrant_delete_func,
):
    """个人文档软删除 + 调用向量清理"""
    doc = get_personal_doc_by_id(db, doc_id, owner_user_id)
    if not doc:
        return None
    doc.is_deleted = True
    logger.info(f"soft delete personal doc {doc_id}")
    if qdrant_delete_func is not None:
        try:
            qdrant_delete_func(doc_id, KnowledgeType.PERSONAL, None, owner_user_id)
            logger.info(f"success delete vector for personal doc {doc_id}")
        except Exception as e:
            logger.error(f"Qdrant vector delete fail personal doc={doc_id}, err={str(e)}")
    db.commit()
    db.refresh(doc)
    return doc


def update_personal_doc_vector_sync_status(
    db: Session,
    doc_id: str,
    owner_user_id: str,
    vector_sync_status: str,
    vector_sync_msg: str | None = None,
    chunk_count: int | None = None,
    vector_synced_at: datetime | None = None,
) -> Document | None:
    doc = get_personal_doc_by_id(db, doc_id, owner_user_id)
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
    logger.info(f"personal doc {doc_id} vector sync -> {vector_sync_status}")
    return doc


def reset_personal_doc_vector_pending(db: Session, doc_id: str, owner_user_id: str):
    """给重跑向量接口使用：重置为 pending，清空消息"""
    doc = get_personal_doc_by_id(db, doc_id, owner_user_id)
    if not doc:
        return None
    doc.vector_sync_status = "pending"
    doc.vector_sync_msg = None
    db.commit()
    db.refresh(doc)
    return doc


def existing_personal_doc_ids(db: Session, doc_id_list: list[str], kb_id: str, owner_user_id: str) -> set[str]:
    if not doc_id_list:
        return set()
    rows = db.query(Document.doc_id).filter(
        Document.doc_id.in_(doc_id_list),
        Document.knowledge_type == kb_id,
        Document.owner_user_id == owner_user_id,
        Document.knowledge_type == KnowledgeType.PERSONAL,
        Document.is_deleted == False
    ).all()
    return {r.doc_id for r in rows}
