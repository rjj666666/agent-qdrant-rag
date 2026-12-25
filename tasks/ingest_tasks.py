from http import client
import requests
from celery.utils.log import get_task_logger
from qdrant_client.models import FieldCondition, Filter, MatchValue
from sqlalchemy.orm import Session
import asyncio

from celery_app import app
from db.crud.document import get_doc_by_id
from db.models import SessionLocal
from db.crud import update_doc_vector_sync_status
from tools.rag_retrieve_tool import parse_file_and_ingest
from rag.qdrant_store import delete_doc_chunks, ensure_collection, get_collection_name, client
from utils.logger import logger
from datetime import datetime
from config.constants import KnowledgeType

task_logger = get_task_logger(__name__)


@app.task(
    bind=True,
    autoretry_for=(requests.exceptions.RequestException, ConnectionError, TimeoutError),
    retry_backoff=3,
    retry_kwargs={"max_retries": 3}
)
def ingest_document_task(self, knowledge_type, owner_user_id, team_id, doc_id):
    db: Session = SessionLocal()
    try:
        doc = get_doc_by_id(db, doc_id)
        if not doc:
            msg = "文档在数据库不存在，跳过入库"
            logger.warning(f"{msg} doc_id={doc_id}")
            update_doc_vector_sync_status(
                db,
                doc_id=doc_id,
                vector_sync_status="failed",
                vector_sync_msg=msg
            )
            db.commit()
            return {"ok": False, "doc_id": doc_id, "reason": msg}

        if not doc.owner_user_id:
            msg = "文档 owner_user_id 为空，无法确定向量集合"
            logger.error(f"{msg} doc_id={doc_id}")
            update_doc_vector_sync_status(
                db,
                doc_id=doc_id,
                vector_sync_status="failed",
                vector_sync_msg=msg
            )
            db.commit()
            return {"ok": False, "doc_id": doc_id, "reason": msg}

        kt = KnowledgeType(doc.knowledge_type)
        # 修正顺序：knowledge_type, team_id, owner_user_id
        coll_name = get_collection_name(kt, doc.team_id, doc.owner_user_id)

        filter_cond = Filter(
            must=[FieldCondition(key="metadata.doc_id", match=MatchValue(value=doc_id))]
        )
        offset = None
        total_cleared = 0
        batch_size = 100

        while True:
            coll_name = get_collection_name(knowledge_type, team_id, owner_user_id)
            ensure_collection(knowledge_type, team_id, owner_user_id)
            scroll_result, next_offset = client.scroll(
                collection_name=coll_name,
                scroll_filter=filter_cond,
                offset=offset,
                limit=batch_size,
                with_payload=True,
                with_vectors=False
            )
            if not scroll_result:
                break

            point_ids = [p.id for p in scroll_result]
            batch_count = len(point_ids)
            total_cleared += batch_count
            logger.info(f"[ingest-pre-clean] doc_id={doc_id}, batch found {batch_count} old points")

            client.delete(collection_name=coll_name, points=point_ids)
            logger.info(f"[ingest-pre-clean] doc_id={doc_id}, batch deleted ok")

            offset = next_offset
            if offset is None:
                break

        logger.info(f"[ingest-pre-clean] doc_id={doc_id}, total cleared old points: {total_cleared}")

        chunk_count = asyncio.run(parse_file_and_ingest(
            knowledge_type=knowledge_type,
            owner_user_id=owner_user_id,
            team_id=team_id,
            file=None,
            doc_id=doc_id
        ))
        update_doc_vector_sync_status(
            db,
            doc_id=doc_id,
            vector_sync_status="success",
            chunk_count=chunk_count,
            vector_synced_at=datetime.now()
        )
        db.commit()
        return {"ok": True, "doc_id": doc_id, "chunk_count": chunk_count, "pre_cleared": total_cleared}

    except Exception as e:
        retries = self.request.retries
        max_ret = self.max_retries
        task_logger.exception(f"ingest failed doc {doc_id}, retry {retries}/{max_ret}")
        if retries >= max_ret:
            update_doc_vector_sync_status(
                db,
                doc_id=doc_id,
                vector_sync_status="failed",
                vector_sync_msg=f"向量处理失败，已耗尽重试次数：{str(e)}"
            )
            db.commit()
        raise
    finally:
        try:
            db.rollback()
        except Exception:
            pass
        db.close()


@app.task(
    bind=True,
    autoretry_for=(requests.exceptions.RequestException, ConnectionError, TimeoutError),
    retry_backoff=2,
    retry_kwargs={"max_retries": 2}
)
def clean_kb_vector_task(self, knowledge_type, team_id, owner_user_id, doc_ids):
    """批量删除一批文档对应的向量"""
    kt = KnowledgeType(knowledge_type)
    for doc_id in doc_ids:
        try:
            delete_doc_chunks(
                knowledge_type=kt,
                team_id=team_id,
                owner_user_id=owner_user_id,
                doc_id=doc_id
            )
        except Exception as e:
            task_logger.exception(f"清理向量异常 doc_id={doc_id}")
            continue
    return {"ok": True, "cleaned_doc_ids": doc_ids}
