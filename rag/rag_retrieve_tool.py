import re
from typing import Optional

from langchain_core.documents import Document
from sqlalchemy.orm import Session

from rag.qdrant_store import search_docs
from rag.security import INJECTION_PATTERNS, sanitize_user_query
from config.constants import KnowledgeType
from db.crud.document import existing_doc_ids_personal, existing_doc_ids_team_approved
from db.models import KnowledgeBase, Document as DB_Document
from utils.logger import logger


def sanitize_retrieved_content(text: str) -> str:
    risk_re = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)
    return risk_re.sub("[内容被屏蔽]", text)


def retrieve_with_rerank(
    db: Session,
    query: str,
    kb_id: Optional[str] = None,
    team_id: Optional[str] = None,
    vector_top_k: int = 5,
    doc_id: Optional[str] = None   # 新增
) -> list[Document]:
    if not kb_id and not team_id:
        logger.error("检索失败：kb_id、team_id 同时为空，禁止无范围检索！")
        return []

    clean_query, risky = sanitize_user_query(query)
    if risky:
        logger.warning("检索请求命中风险关键词，继续检索，后续由审核流程管控")

    if kb_id:
        kb: Optional[KnowledgeBase] = db.query(KnowledgeBase).filter(
            KnowledgeBase.kb_id == kb_id
        ).first()
        if not kb:
            logger.warning(f"kb_id={kb_id} 知识库不存在，检索返回空")
            return []

        knowledge_type = KnowledgeType(kb.knowledge_type)
        owner_user_id = kb.owner_user_id
        team_id_for_coll = kb.team_id

        raw_docs = search_docs(
            knowledge_type=knowledge_type,
            team_id=team_id_for_coll,
            owner_user_id=owner_user_id,
            kb_id=kb_id,
            query=clean_query,
            top_k=vector_top_k,
            doc_id=doc_id   # 传给 search_docs，Qdrant 层先过滤
        )
        scope = f"kb_id={kb_id}"
    else:
        logger.warning("使用 team_id 全量检索，需要补齐知识库上下文，建议统一走 kb_id 检索")
        return []

    # ========== 按知识库类型分流校验 ==========
    doc_id_list = [
        d.metadata["doc_id"]
        for d in raw_docs
        if "doc_id" in d.metadata
    ]
    logger.info(f"【调试】向量召回拿到的原始 doc_id：{[d.metadata.get('doc_id') for d in raw_docs]}")
    logger.info(f"【调试】待校验 doc_id 列表：{doc_id_list}")
    logger.info(f"【调试】知识库类型：{knowledge_type}")

    if knowledge_type == KnowledgeType.PERSONAL:
        valid_id_set = existing_doc_ids_personal(db, doc_id_list, kb_id, owner_user_id)
        logger.info(f"【调试】个人库，existing_doc_ids_personal 返回有效集合：{valid_id_set}")
    else:
        valid_id_set = existing_doc_ids_team_approved(db, doc_id_list)
        logger.info(f"【调试】团队库，existing_doc_ids_team_approved 返回有效集合：{valid_id_set}")

    # 二次校验，文档必须属于当前 kb_id
    if valid_id_set:
        rows = db.query(DB_Document.doc_id).filter(
            DB_Document.doc_id.in_(valid_id_set),
            DB_Document.kb_id == kb_id
        ).all()
        in_kb_ids = {r.doc_id for r in rows}
        logger.info(f"【调试】二次 kb 归属过滤后：{in_kb_ids}")
    else:
        in_kb_ids = set()

    filtered_docs = [
        d for d in raw_docs
        if d.metadata.get("doc_id", "") in in_kb_ids
    ]

    # 如果指定了 doc_id，再强过滤一遍，只留该文档
    if doc_id:
        filtered_docs = [
            d for d in filtered_docs
            if d.metadata.get("doc_id") == doc_id
        ]
        logger.info(f"【单文档限定过滤】doc_id={doc_id}, 保留数量：{len(filtered_docs)}")

    logger.info(f"[RAG过滤] 原始召回 {len(raw_docs)}，过滤后保留 {len(filtered_docs)}")
    # ==========================================
    for doc in filtered_docs:
        doc.page_content = sanitize_retrieved_content(doc.page_content)
    logger.info(f"[RAG检索] {scope}, query={clean_query[:30]}..., 召回切片数: {len(filtered_docs)}")
    return filtered_docs
