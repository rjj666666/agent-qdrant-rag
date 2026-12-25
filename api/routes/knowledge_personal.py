import json
import hashlib
import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, Form, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel

from config.settings import settings
from db.base import get_db
from db.crud import (
    create_kb, get_kb_by_id, list_user_personal_kb,
    update_kb_name, soft_delete_kb, merge_kb, undo_merge_kb
)
from db.crud.document_personal import (
    create_personal_document,
    get_personal_doc_by_id,
    reset_personal_doc_vector_pending,
    list_personal_docs_by_kb,
    delete_personal_doc_with_vector_clean
)
from db.models import User, Document
from middleware.auth_middleware import get_current_user
from middleware.limiter import limiter
from config.constants import KnowledgeType
from tasks.ingest_tasks import ingest_document_task
from tasks.clean_tasks import clean_doc_vector_task
from utils.file_check import check_file_content
from utils.logger import logger
from schemas.knowledge_schema import DocumentUploadMeta, DocumentUploadResponse
from utils.file_parser import extract_text_from_file

router = APIRouter(tags=["personal-knowledge"])

ALLOW_SUFFIX = {"pdf", "txt", "docx"}
MAX_SIZE = 20 * 1024 * 1024

UPLOAD_DIR = Path(settings.UPLOAD_DIR).resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


class CreatePersonalKBReq(BaseModel):
    name: str
    description: str | None = None


class UpdateKBNameReq(BaseModel):
    name: str


class MergeKBReq(BaseModel):
    source_kb_id: str
    target_kb_id: str


def is_subpath(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


# ========== 个人知识库管理 ==========
@router.post("/knowledge/personal")
@limiter.limit("10/minute")
def create_personal_kb(
    request: Request,
    body: CreatePersonalKBReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = create_kb(
        db=db,
        owner_user_id=current_user.user_id,
        name=body.name,
        description=body.description,
        knowledge_type=KnowledgeType.PERSONAL,
        team_id=None
    )
    return {
        "ok": True,
        "kb_id": kb.kb_id,
        "name": kb.name,
        "description": kb.description
    }


@router.get("/knowledge/personal")
@limiter.limit("30/minute")
def list_personal_kb(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    items = list_user_personal_kb(db, current_user.user_id)
    return {
        "list": [
            {
                "kb_id": kb.kb_id,
                "name": kb.name,
                "description": kb.description,
                "visibility": kb.visibility,
                "merged_into_kb_id": kb.merged_into_kb_id,
                "create_time": kb.create_time
            }
            for kb in items
        ]
    }


@router.get("/knowledge/personal/{kb_id}")
@limiter.limit("30/minute")
def get_personal_kb_detail(
    request: Request,
    kb_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    if kb.knowledge_type != KnowledgeType.PERSONAL or kb.owner_user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="无权访问该知识库")

    return {
        "kb_id": kb.kb_id,
        "name": kb.name,
        "description": kb.description,
        "knowledge_type": kb.knowledge_type,
        "visibility": kb.visibility,
        "merged_into_kb_id": kb.merged_into_kb_id,
        "create_time": kb.create_time
    }

@router.get("/knowledge/personal/{kb_id}/docs")
@limiter.limit("30/minute")
def list_personal_kb_docs(
    request: Request,
    kb_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    # 先校验知识库归属
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    if kb.knowledge_type != KnowledgeType.PERSONAL or kb.owner_user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="无权访问")

    from db.crud.document_personal import list_personal_docs_by_kb
    docs = list_personal_docs_by_kb(db, kb_id, current_user.user_id)

    return {
        "list": [
            {
                "doc_id": d.doc_id,
                "file_name": d.file_name,
                "file_type": d.file_type,
                "doc_audit_status": d.doc_audit_status,
                "vector_sync_status": d.vector_sync_status,
                "vector_sync_msg": d.vector_sync_msg,
                "chunk_count": d.chunk_count,
                "create_time": d.create_time
            }
            for d in docs
        ]
    }


@router.patch("/knowledge/personal/{kb_id}/name")
@limiter.limit("10/minute")
def patch_personal_kb_name(
    request: Request,
    kb_id: str,
    body: UpdateKBNameReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    if kb.knowledge_type != KnowledgeType.PERSONAL or kb.owner_user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="无权修改")

    kb = update_kb_name(db, kb, body.name)
    return {"ok": True, "kb_id": kb.kb_id, "name": kb.name}


@router.delete("/knowledge/personal/{kb_id}")
@limiter.limit("5/minute")
def delete_personal_kb(
    request: Request,
    kb_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    if kb.knowledge_type != KnowledgeType.PERSONAL or kb.owner_user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="无权删除")

    soft_delete_kb(db, kb)
    return {"ok": True, "kb_id": kb_id, "msg": "个人知识库已标记删除"}


@router.post("/knowledge/personal/merge")
@limiter.limit("5/minute")
def merge_personal_kb(
    request: Request,
    body: MergeKBReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    src = get_kb_by_id(db, body.source_kb_id)
    dst = get_kb_by_id(db, body.target_kb_id)
    if not src or not dst:
        raise HTTPException(status_code=404, detail="知识库不存在")
    if src.knowledge_type != KnowledgeType.PERSONAL or dst.knowledge_type != KnowledgeType.PERSONAL:
        raise HTTPException(status_code=400, detail="只能合并个人知识库")
    if src.owner_user_id != current_user.user_id or dst.owner_user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="只能合并自己的知识库")

    try:
        merge_kb(db, source_kb_id=body.source_kb_id, target_kb_id=body.target_kb_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "source_kb_id": body.source_kb_id, "target_kb_id": body.target_kb_id}


@router.post("/knowledge/personal/{kb_id}/undo-merge")
@limiter.limit("5/minute")
def undo_merge_personal_kb(
    request: Request,
    kb_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    kb = get_kb_by_id(db, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    if kb.knowledge_type != KnowledgeType.PERSONAL or kb.owner_user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="无权撤销合并")

    try:
        undo_merge_kb(db, kb_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "kb_id": kb_id}


# ========== 文档上传 ==========
@router.post("/knowledge/personal/upload", response_model=DocumentUploadResponse)
@limiter.limit(settings.UPLOAD_RATE_LIMIT)
async def upload_personal_knowledge(
    request: Request,
    file: UploadFile = File(...),
    meta: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"

    try:
        upload_meta = DocumentUploadMeta(**json.loads(meta))
    except Exception:
        raise HTTPException(status_code=400, detail="meta 参数不是合法 JSON")

    if not file.filename:
        raise HTTPException(status_code=400, detail="文件名不能为空")

    if upload_meta.knowledge_type != KnowledgeType.PERSONAL or upload_meta.team_id is not None:
        raise HTTPException(status_code=400, detail="个人上传接口，仅支持个人知识库，team_id 必须为 null")

    kb_id = upload_meta.kb_id
    kb = get_kb_by_id(db, kb_id)
    if not kb or kb.knowledge_type != KnowledgeType.PERSONAL or kb.owner_user_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="不能上传到不属于自己的个人知识库")

    name = file.filename.strip()
    suffix = name.split(".")[-1].lower()
    if suffix not in ALLOW_SUFFIX:
        raise HTTPException(status_code=400, detail="仅支持 pdf / txt / docx 文档")

    content = await file.read()
    if len(content) > MAX_SIZE:
        raise HTTPException(status_code=400, detail="上传文件不能超过20MB")

    file_md5 = hashlib.md5(content).hexdigest()

    # 修改：同知识库、md5 一致、未软删除才拦截
    existing_doc = db.query(Document).filter(
        Document.kb_id == kb_id,
        Document.file_md5 == file_md5,
        Document.is_deleted == False
    ).first()
    if existing_doc:
        raise HTTPException(status_code=409, detail="该文档你已提交过这个版本")

    doc_id = f"doc_{uuid.uuid4().hex}"
    safe_filename = f"{doc_id}.{suffix}"
    save_path = UPLOAD_DIR / safe_filename
    file_save_path = str(save_path.resolve())

    if not is_subpath(save_path, UPLOAD_DIR):
        logger.warning(f"upload path escape: {save_path}")
        raise HTTPException(status_code=400, detail="文件路径非法")

    with save_path.open("wb") as f:
        f.write(content)

    if suffix == "txt":
        if save_path.stat().st_size == 0:
            save_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="txt 文件不能为空")
    else:
        if not check_file_content(save_path, suffix):
            save_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="文件内容与后缀不匹配，拒绝上传")

    doc = create_personal_document(
        db=db,
        doc_id=doc_id,
        kb_id=kb_id,
        owner_user_id=current_user.user_id,
        file_name=file.filename,
        file_type=suffix,
        file_path=file_save_path,
        file_md5=file_md5,
    )

    logger.info(f"准备推送 ingest 任务，doc_id={doc_id}")
    try:
        ingest_document_task.apply_async(
            kwargs={
                "knowledge_type": KnowledgeType.PERSONAL,
                "owner_user_id": current_user.user_id,
                "team_id": None,
                "doc_id": doc_id
            },
            queue="ingest"
        )
        logger.info(f"ingest 任务推送成功，doc_id={doc_id}")
    except Exception as e:
        logger.exception("submit ingest celery task failed")
        doc.vector_sync_status = "failed"
        doc.vector_sync_msg = "任务队列投递失败"
        db.commit()

    return DocumentUploadResponse(
        ok=True,
        msg="上传成功，向量处理排队中",
        doc=doc
    )



# ========== 删除文档（软删除 + 向量清理） ==========
@router.delete("/document/{doc_id}")
@limiter.limit(settings.DOC_DELETE_RATE_LIMIT)
def del_personal_document(
    request: Request,
    doc_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    logger.info(f"收到个人文档删除请求，doc_id={doc_id}, user_id={current_user.user_id}")

    doc = get_personal_doc_by_id(db, doc_id, current_user.user_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在或无权操作")

    def qdrant_clean_func(did, kt, tid, oid):
        clean_doc_vector_task.apply_async(
            kwargs={
                "doc_id": did,
                "knowledge_type": kt,
                "team_id": tid,
                "owner_user_id": oid,
            },
            queue="ingest"
        )

    delete_personal_doc_with_vector_clean(db, doc_id, current_user.user_id, qdrant_clean_func)
    return {"ok": True, "doc_id": doc_id, "msg": "个人文档已标记删除，向量清理任务已下发"}


# ========== 预览、下载、重跑向量 ==========
@router.get("/knowledge/personal/document/{doc_id}/preview")
@limiter.limit("30/minute")
def preview_personal_document(
    request: Request,
    doc_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    doc = get_personal_doc_by_id(db, doc_id, current_user.user_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在或无权预览")

    file_path = Path(doc.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件丢失")

    try:
        text = extract_text_from_file(file_path, doc.file_type)
    except Exception as e:
        logger.exception("preview parse failed")
        raise HTTPException(status_code=500, detail="文档解析失败")

    return {"ok": True, "doc_id": doc_id, "file_name": doc.file_name, "content": text}


@router.get("/knowledge/personal/document/{doc_id}/download")
@limiter.limit("10/minute")
def download_personal_document(
    request: Request,
    doc_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    doc = get_personal_doc_by_id(db, doc_id, current_user.user_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在或无权下载")

    file_path = Path(doc.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件丢失")

    return FileResponse(
        path=file_path,
        filename=doc.file_name,
        media_type="application/octet-stream"
    )


@router.post("/knowledge/personal/document/{doc_id}/re-ingest")
@limiter.limit("5/minute")
def re_ingest_personal_document(
    request: Request,
    doc_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    doc = get_personal_doc_by_id(db, doc_id, current_user.user_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在或无权重跑向量")

    reset_personal_doc_vector_pending(db, doc_id, current_user.user_id)
    # 先清旧向量，再重新 ingest
    try:
        clean_doc_vector_task.apply_async(
            kwargs={
                "doc_id": doc_id,
                "knowledge_type": KnowledgeType.PERSONAL,
                "team_id": None,
                "owner_user_id": current_user.user_id,
            },
            queue="ingest"
        )
        ingest_document_task.apply_async(
            kwargs={
                "knowledge_type": KnowledgeType.PERSONAL,
                "owner_user_id": current_user.user_id,
                "team_id": None,
                "doc_id": doc_id
            },
            queue="ingest"
        )
        logger.info(f"re-ingest 清理+重跑任务下发成功，doc_id={doc_id}")
    except Exception as e:
        logger.exception("re-ingest submit failed")
        raise HTTPException(status_code=500, detail="任务投递失败")

    return {"ok": True, "doc_id": doc_id, "msg": "旧向量清理 + 向量重跑任务已下发"}
