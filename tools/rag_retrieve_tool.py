from langchain_core.tools import tool
from rag.qdrant_store import (
    search_docs,
    ingest_document_chunks,
    delete_doc_chunks
)
from rag.rag_retrieve_tool import retrieve_with_rerank
from config.constants import KnowledgeType
from langchain_core.documents import Document
from sqlalchemy.orm import Session
from db.base import get_db
from db.crud import get_doc_by_id

import uuid
import asyncio
from io import BytesIO
from pathlib import Path
from pypdf import PdfReader
from docx import Document as DocxDocument
from fastapi import UploadFile
from utils.logger import logger


CHUNK_SIZE = 800
CHUNK_OVERLAP = 128


def _rag_search_impl(
    knowledge_type: KnowledgeType,
    owner_user_id: str,
    team_id: str | None,
    query: str,
    kb_id: str | None = None,
    top_k: int = 4,
    doc_id: Optional[str] = None   # 新增
):
    db = next(get_db())
    try:
        logger.info(f"【检索入参】kb_id={kb_id}, team_id={team_id}, owner={owner_user_id}, doc_id={doc_id}")
        docs = retrieve_with_rerank(
            db=db,
            kb_id=kb_id,
            team_id=team_id,
            query=query,
            vector_top_k=top_k,
            doc_id=doc_id   # 传给下层检索
        )
        logger.info(f"【重排后拿到文档数量】{len(docs)}")
        for idx, d in enumerate(docs):
            logger.info(f"【doc {idx}】meta={d.metadata}, content_preview={d.page_content[:60]}")

        result = []
        for d in docs:
            meta = d.metadata or {}
            result.append({
                "content": d.page_content,
                "source": meta.get("source_name", ""),
                "doc_id": meta.get("doc_id", "")
            })
        return result
    finally:
        db.close()



@tool
def rag_search(query: str) -> str:
    """
    RAG知识库检索工具，由agent_graph里的safe_tool_node负责传入上下文参数，
    这里仅作为工具签名占位，实际执行逻辑在 safe_tool_node 调用 _rag_search_impl
    Args:
        query: 用户检索问题
    """
    return ""


# 内部辅助：单独拿文档（自己开会话，隔离）
def _get_doc_sync(doc_id: str):
    db = next(get_db())
    try:
        return get_doc_by_id(db, doc_id)
    finally:
        db.close()


async def parse_file_and_ingest(
    knowledge_type: KnowledgeType | str,
    owner_user_id: str,
    team_id: str | None,
    file: UploadFile | None,
    doc_id: str
) -> int:
    if isinstance(knowledge_type, str):
        knowledge_type = KnowledgeType(knowledge_type)

    if file is not None:
        raise ValueError("上传分支需要调整，需要传入 kb_id")
    else:
        doc = await asyncio.to_thread(_get_doc_sync, doc_id)
        if not doc:
            raise ValueError(f"doc_id={doc_id} 在数据库不存在")
        kb_id = doc.kb_id
        p = Path(doc.file_path)
        if not p.exists():
            raise FileNotFoundError(f"本地文件不存在: {doc.file_path}")
        filename = doc.file_name

        def read_file(path: Path):
            with path.open("rb") as f:
                return f.read()
        file_bytes = await asyncio.to_thread(read_file, p)

    bio = BytesIO(file_bytes)
    suffix = Path(filename).suffix.lower()

    full_text = ""
    if suffix == ".pdf":
        reader = PdfReader(bio)
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                full_text += page_text + "\n"
    elif suffix == ".docx":
        docx = DocxDocument(bio)
        for para in docx.paragraphs:
            full_text += para.text + "\n"
    elif suffix == ".txt":
        full_text = bio.read().decode("utf-8", errors="ignore")
    else:
        raise ValueError(f"不支持的文件类型：{filename}，仅支持 pdf / txt / docx")

    full_text = full_text.strip()
    if not full_text:
        raise ValueError("文档内没有提取到有效文本")

    chunks = []
    start = 0
    text_len = len(full_text)
    while start < text_len:
        end = start + CHUNK_SIZE
        chunk = full_text[start:end]
        chunks.append(Document(
            page_content=chunk,
            metadata={
                "source_name": filename,
                "doc_id": doc_id,
                "kb_id": kb_id
            }
        ))
        start = end - CHUNK_OVERLAP

    chunk_count = len(chunks)
    if chunk_count == 0:
        return 0

    ingest_document_chunks(
        knowledge_type=knowledge_type,
        team_id=team_id,
        owner_user_id=owner_user_id,
        doc_id=doc_id,
        kb_id=kb_id,
        chunks=chunks
    )
    return chunk_count


def delete_qdrant_doc(
    knowledge_type: KnowledgeType,
    owner_user_id: str,
    team_id: str | None,
    doc_id: str
):
    delete_doc_chunks(
        knowledge_type=knowledge_type,
        team_id=team_id,
        owner_user_id=owner_user_id,
        doc_id=doc_id
    )
