from pathlib import Path
from datetime import datetime, timezone
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from db.base import get_db
from db.crud import  get_doc_by_id, list_accessible_docs, get_membership
from db.models import User
from middleware.auth_middleware import get_current_user
from middleware.limiter import limiter
from config.constants import KnowledgeType, UserRole, DocAuditStatus
from config.settings import settings
from tools.rag_retrieve_tool import delete_qdrant_doc, parse_file_and_ingest
from utils.logger import logger
from utils.file_check import check_file_content

router = APIRouter(prefix="/knowledge", tags=["knowledge-retry"])


def is_subpath(child: Path, parent: Path) -> bool:
    """兼容低版本 Python，替代 is_relative_to"""
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def verify_file_safe(fp: Path, suffix: str) -> tuple[bool, str]:
    if not fp.exists():
        return False, "文件不存在"
    try:
        stat = fp.stat()
    except Exception:
        return False, "读取文件失败"
    if stat.st_size == 0:
        return False, "空文件"
    if suffix == "txt":
        return True, "ok"
    if not check_file_content(fp, suffix):
        return False, "文件内容与后缀不匹配，疑似篡改"
    return True, "ok"


class RetryIngestBody(BaseModel):
    doc_id: str
    overwrite: bool = False


@router.post("/document/retry-ingest")
@limiter.limit(settings.RETRY_INGEST_RATE_LIMIT)
async def retry_ingest_document(
    request: Request,
    body: RetryIngestBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"

    doc_id = body.doc_id
    overwrite = body.overwrite
    doc = get_doc_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    # 权限校验
    if doc.knowledge_type == KnowledgeType.PERSONAL:
        if doc.owner_user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="无权重试别人的个人文档")
    else:
        mem = get_membership(db, doc.team_id, current_user.user_id)
        if not mem:
            raise HTTPException(status_code=403, detail="不属于该团队")
        if (
            mem.role not in (UserRole.TEAM_ADMIN.value, UserRole.AUDITOR.value)
            and doc.owner_user_id != current_user.user_id
        ):
            raise HTTPException(status_code=403, detail="无权限重试该团队文档")

    if doc.doc_audit_status != DocAuditStatus.PASS:
        raise HTTPException(status_code=400, detail="仅已审核通过的文档支持重试")

    fp = Path(doc.file_path).resolve()
    knowledge_root = Path(settings.KNOWLEDGE_DIR).resolve()
    if not is_subpath(fp, knowledge_root):
        logger.warning(f"非法文件路径访问：{fp}")
        raise HTTPException(status_code=400, detail="文件路径非法")

    suffix = doc.file_type.lower()
    safe_ok, safe_msg = verify_file_safe(fp, suffix)
    if not safe_ok:
        raise HTTPException(status_code=400, detail=f"文件校验失败：{safe_msg}")

    try:
        if overwrite:
            delete_qdrant_doc(
                knowledge_type=doc.knowledge_type,
                owner_user_id=doc.owner_user_id,
                team_id=doc.team_id,
                doc_id=doc.doc_id
            )
        chunk_count = await parse_file_and_ingest(
            knowledge_type=doc.knowledge_type,
            owner_user_id=doc.owner_user_id,
            team_id=doc.team_id,
            file_path=str(fp),
            doc_id=doc.doc_id,
            db=db
        )
        doc.chunk_count = chunk_count
        doc.vector_sync_status = "success"
        doc.vector_sync_msg = None
        doc.vector_synced_at = datetime.now(timezone)
        db.commit()
        db.refresh(doc)
    except Exception as e:
        logger.error(f"retry ingest failed doc={doc_id}, err={e}", exc_info=True)
        doc.vector_sync_status = "failed"
        doc.vector_sync_msg = "重试向量入库失败"
        db.commit()
        db.refresh(doc)
        raise HTTPException(status_code=500, detail="重试向量入库失败，请稍后重试")

    return {
        "ok": True,
        "doc_id": doc_id,
        "new_chunk_count": chunk_count,
        "msg": "重试向量入库成功"
    }


class BatchTeamRetryBody(BaseModel):
    team_id: str
    overwrite: bool = False
    force: bool = False


@router.post("/document/batch-team-retry-ingest")
@limiter.limit(settings.BATCH_TEAM_RETRY_RATE_LIMIT)
async def batch_team_retry_ingest(
    request: Request,
    body: BatchTeamRetryBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"

    team_id = body.team_id
    overwrite = body.overwrite
    force = body.force

    # 防止越权刷别的团队
    if current_user.team_id != team_id:
        raise HTTPException(status_code=403, detail="不能批量重试其他团队文档")

    mem = get_membership(db, team_id, current_user.user_id)
    if not mem:
        raise HTTPException(status_code=403, detail="不属于该团队，无法批量重试")
    if mem.role not in (UserRole.TEAM_ADMIN.value, UserRole.AUDITOR.value):
        raise HTTPException(status_code=403, detail="只有团队管理员、审核员可以批量重刷")

    docs = list_accessible_docs(db, current_user)
    target_docs = []
    for d in docs:
        if (
            d.team_id == team_id
            and d.knowledge_type == KnowledgeType.TEAM
            and d.doc_audit_status == DocAuditStatus.PASS
        ):
            if force or d.chunk_count == 0:
                target_docs.append(d)

    if len(target_docs) > settings.MAX_BATCH_RETRY_COUNT:
        raise HTTPException(
            status_code=400,
            detail=f"批量重试一次最多支持 {settings.MAX_BATCH_RETRY_COUNT} 条文档"
        )

    result = {
        "total": len(target_docs),
        "success": 0,
        "fail": 0,
        "failed_doc_ids": []
    }

    for doc in target_docs:
        fp = Path(doc.file_path).resolve()
        knowledge_root = Path(settings.KNOWLEDGE_DIR).resolve()
        if not is_subpath(fp, knowledge_root):
            result["fail"] += 1
            result["failed_doc_ids"].append({"doc_id": doc.doc_id, "reason": "文件路径非法"})
            continue

        suffix = doc.file_type.lower()
        safe_ok, safe_msg = verify_file_safe(fp, suffix)
        if not safe_ok:
            result["fail"] += 1
            result["failed_doc_ids"].append({"doc_id": doc.doc_id, "reason": safe_msg})
            continue

        try:
            if overwrite:
                delete_qdrant_doc(
                    knowledge_type=doc.knowledge_type,
                    owner_user_id=doc.owner_user_id,
                    team_id=doc.team_id,
                    doc_id=doc.doc_id
                )
            chunk_count = await parse_file_and_ingest(
                knowledge_type=doc.knowledge_type,
                owner_user_id=doc.owner_user_id,
                team_id=doc.team_id,
                file_path=str(fp),
                doc_id=doc.doc_id,
                db=db
            )
            doc.chunk_count = chunk_count
            doc.vector_sync_status = "success"
            doc.vector_sync_msg = None
            doc.vector_synced_at = datetime.now(timezone)
            db.commit()
            db.refresh(doc)
            result["success"] += 1
        except Exception as e:
            logger.error(f"batch team retry failed doc={doc.doc_id}, err={e}", exc_info=True)
            doc.vector_sync_status = "failed"
            doc.vector_sync_msg = "批量重试向量入库失败"
            db.commit()
            db.refresh(doc)
            result["fail"] += 1
            result["failed_doc_ids"].append({"doc_id": doc.doc_id, "reason": "内部处理异常"})

    return {
        "ok": True,
        "team_id": team_id,
        "summary": result
    }


class BatchPersonalRetryBody(BaseModel):
    overwrite: bool = False
    force: bool = False


@router.post("/document/batch-personal-retry-ingest")
@limiter.limit(settings.BATCH_PERSONAL_RETRY_RATE_LIMIT)
async def batch_personal_retry_ingest(
    request: Request,
    body: BatchPersonalRetryBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"

    user_id = current_user.user_id
    overwrite = body.overwrite
    force = body.force

    docs = list_accessible_docs(db, current_user)
    target_docs = []
    for d in docs:
        if (
            d.knowledge_type == KnowledgeType.PERSONAL
            and d.owner_user_id == user_id
            and d.doc_audit_status == DocAuditStatus.PASS
        ):
            if force or d.chunk_count == 0:
                target_docs.append(d)

    if len(target_docs) > settings.MAX_BATCH_RETRY_COUNT:
        raise HTTPException(
            status_code=400,
            detail=f"批量重试一次最多支持 {settings.MAX_BATCH_RETRY_COUNT} 条文档"
        )

    result = {
        "total": len(target_docs),
        "success": 0,
        "fail": 0,
        "failed_doc_ids": []
    }

    for doc in target_docs:
        fp = Path(doc.file_path).resolve()
        knowledge_root = Path(settings.KNOWLEDGE_DIR).resolve()
        if not is_subpath(fp, knowledge_root):
            result["fail"] += 1
            result["failed_doc_ids"].append({"doc_id": doc.doc_id, "reason": "文件路径非法"})
            continue

        suffix = doc.file_type.lower()
        safe_ok, safe_msg = verify_file_safe(fp, suffix)
        if not safe_ok:
            result["fail"] += 1
            result["failed_doc_ids"].append({"doc_id": doc.doc_id, "reason": safe_msg})
            continue

        try:
            if overwrite:
                delete_qdrant_doc(
                    knowledge_type=doc.knowledge_type,
                    owner_user_id=doc.owner_user_id,
                    team_id=None,
                    doc_id=doc.doc_id
                )
            chunk_count = await parse_file_and_ingest(
                knowledge_type=doc.knowledge_type,
                owner_user_id=doc.owner_user_id,
                team_id=None,
                file_path=str(fp),
                doc_id=doc.doc_id,
                db=db
            )
            doc.chunk_count = chunk_count
            doc.vector_sync_status = "success"
            doc.vector_sync_msg = None
            doc.vector_synced_at = datetime.now(timezone)
            db.commit()
            db.refresh(doc)
            result["success"] += 1
        except Exception as e:
            logger.error(f"personal batch retry failed doc={doc.doc_id}, err={e}", exc_info=True)
            doc.vector_sync_status = "failed"
            doc.vector_sync_msg = "批量重试向量入库失败"
            db.commit()
            db.refresh(doc)
            result["fail"] += 1
            result["failed_doc_ids"].append({"doc_id": doc.doc_id, "reason": "内部处理异常"})

    return {
        "ok": True,
        "owner_user_id": user_id,
        "summary": result
    }
