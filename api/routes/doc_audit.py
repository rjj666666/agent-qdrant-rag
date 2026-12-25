import csv
from datetime import datetime
import io
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from db.base import get_db
from db.crud import  get_membership, audit_team_document, list_doc_audit_logs, list_pending_team_docs
from db.models import User
from middleware.auth_middleware import get_current_user
from middleware.limiter import limiter
from config.constants import KnowledgeType, UserRole, DocAuditStatus
from config.settings import settings
from schemas.knowledge_schema import DocAuditAction
from tools.rag_retrieve_tool import parse_file_and_ingest
from utils.logger import logger
from utils.file_check import check_file_content

router = APIRouter(prefix="/doc-audit", tags=["doc-audit"])

MAX_LIMIT = 500
MAX_EXPORT = 2000


def is_subpath(child: Path, parent: Path) -> bool:
    """兼容低版本 Python 替代 is_relative_to"""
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


@router.get("/pending")
@limiter.limit(settings.DOC_AUDIT_LIST_RATE_LIMIT)
def list_pending(
    request: Request,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    limit = min(limit, MAX_LIMIT)
    team_id = current_user.team_id

    mem = get_membership(db, team_id, current_user.user_id)
    if not mem:
        raise HTTPException(status_code=403, detail="不属于该团队，无法查看待审核文档")
    if mem.role not in (UserRole.TEAM_ADMIN.value, UserRole.AUDITOR.value):
        raise HTTPException(status_code=403, detail="没有文档审核权限")

    pending_docs = list_pending_team_docs(db, team_id, limit)
    return {
        "team_id": team_id,
        "list": [
            {
                "doc_id": d.doc_id,
                "knowledge_type": d.knowledge_type,
                "file_name": d.file_name,
                "file_type": d.file_type,
                "chunk_count": d.chunk_count,
                "doc_audit_status": d.doc_audit_status,
                "owner_user_id": d.owner_user_id,
                "create_time": d.create_time
            }
            for d in pending_docs
        ]
    }


@router.post("/action")
@limiter.limit(settings.DOC_AUDIT_ACTION_RATE_LIMIT)
async def audit_action(
    request: Request,
    body: DocAuditAction,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    team_id = current_user.team_id

    mem = get_membership(db, team_id, current_user.user_id)
    if not mem:
        raise HTTPException(status_code=403, detail="不能审核其他团队文档")
    if mem.role not in (UserRole.TEAM_ADMIN.value, UserRole.AUDITOR.value):
        raise HTTPException(status_code=403, detail="没有文档审核权限")

    doc = audit_team_document(db, body.doc_id, body.pass_flag, body.audit_comment, current_user.user_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在或已审核")

    if doc.team_id != team_id:
        raise HTTPException(status_code=403, detail="文档不属于当前团队")

    if doc.doc_audit_status != DocAuditStatus.PENDING.value:
        raise HTTPException(status_code=400, detail="文档已经审核完成，不可重复操作")

    if body.pass_flag:
        fp = Path(doc.file_path)
        knowledge_root = Path(settings.KNOWLEDGE_DIR)
        if not is_subpath(fp, knowledge_root):
            logger.warning(f"非法文件路径访问：{fp}")
            raise HTTPException(status_code=400, detail="文件路径非法")

        suffix = doc.file_type.lower()
        safe_ok, safe_msg = verify_file_safe(fp, suffix)
        if not safe_ok:
            raise HTTPException(status_code=400, detail=f"文件校验失败：{safe_msg}")

        try:
            chunk_count = await parse_file_and_ingest(
                owner_user_id=doc.owner_user_id,
                team_id=doc.team_id,
                knowledge_type=doc.knowledge_type,
                file=None,
                file_path=str(fp),
                doc_id=doc.doc_id,
                db=db
            )
            doc.chunk_count = chunk_count
            doc.vector_sync_status = "success"
            doc.vector_sync_msg = None
            doc.vector_synced_at = datetime.utcnow()
            db.commit()
            db.refresh(doc)
        except Exception as e:
            logger.error(f"审核通过后入库向量失败 doc={doc.doc_id}, err={e}", exc_info=True)
            doc.vector_sync_status = "failed"
            doc.vector_sync_msg = "审核通过，但向量入库失败"
            db.commit()
            db.refresh(doc)
            raise HTTPException(status_code=500, detail="审核通过，但向量入库失败")

    return {
        "ok": True,
        "doc_id": doc.doc_id,
        "status": doc.doc_audit_status,
        "msg": "审核完成"
    }


@router.get("/log-list")
@limiter.limit(settings.DOC_AUDIT_LIST_RATE_LIMIT)
def list_doc_audit_log(
    request: Request,
    limit: int = 200,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    limit = min(limit, MAX_LIMIT)
    offset = max(offset, 0)
    team_id = current_user.team_id

    mem = get_membership(db, team_id, current_user.user_id)
    if not mem:
        raise HTTPException(status_code=403, detail="不属于该团队")
    if mem.role not in (UserRole.TEAM_ADMIN.value, UserRole.AUDITOR.value):
        raise HTTPException(status_code=403, detail="无权查看文档审核日志")

    logs = list_doc_audit_logs(db, team_id, limit=limit, offset=offset)
    return {
        "team_id": team_id,
        "list": [
            {
                "log_id": l.log_id,
                "doc_id": l.doc_id,
                "knowledge_type": l.knowledge_type,
                "owner_user_id": l.owner_user_id,
                "auditor_user_id": l.auditor_user_id,
                "action": l.action,
                "comment": l.comment,
                "create_time": l.create_time
            }
            for l in logs
        ]
    }


@router.get("/log-export-csv")
@limiter.limit(settings.DOC_AUDIT_EXPORT_RATE_LIMIT)
def export_doc_audit_log_csv(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    team_id = current_user.team_id

    mem = get_membership(db, team_id, current_user.user_id)
    if not mem:
        raise HTTPException(status_code=403, detail="不属于该团队")
    if mem.role not in (UserRole.TEAM_ADMIN.value, UserRole.AUDITOR.value):
        raise HTTPException(status_code=403, detail="仅团队管理员、审核员可导出文档审核日志")

    log_list = list_doc_audit_logs(db, team_id, limit=MAX_EXPORT, offset=0)

    output = io.StringIO()
    writer = csv.writer(output)
    header = [
        "log_id",
        "doc_id",
        "team_id",
        "knowledge_type",
        "owner_user_id",
        "auditor_user_id",
        "action",
        "comment",
        "create_time"
    ]
    writer.writerow(header)

    for log in log_list:
        writer.writerow([
            log.log_id,
            log.doc_id,
            log.team_id or "",
            log.knowledge_type,
            log.owner_user_id,
            log.auditor_user_id,
            log.action,
            log.comment or "",
            log.create_time.isoformat() if log.create_time else ""
        ])

    output.seek(0)
    filename = f"doc_audit_log_{team_id}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )
