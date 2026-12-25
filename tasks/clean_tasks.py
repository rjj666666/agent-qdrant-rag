from pathlib import Path
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue
from celery_app import app
from sqlalchemy.orm import Session
from db.models import SessionLocal
from db.crud import get_doc_by_id_include_deleted, update_doc_vector_clean_status, list_deleted_docs_ready_for_file_clean
from rag.qdrant_store import get_collection_name
from utils.logger import logger
from config.constants import KnowledgeType

client = QdrantClient(host="127.0.0.1", port=6333)


@app.task(bind=True, autoretry_for=(Exception,), retry_backoff=3, retry_kwargs={"max_retries": 3})
def clean_doc_vector_task(self, knowledge_type, team_id, owner_user_id, doc_id):
    db: Session = SessionLocal()
    try:
        kt = KnowledgeType(knowledge_type)
        logger.info(f"debug param: doc_id={doc_id}, kt={kt}, owner={owner_user_id}, team={team_id}")
        coll_name = get_collection_name(kt, team_id, str(owner_user_id))

        filter_cond = Filter(
            must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]
        )
        offset = None
        total_found = 0
        batch_size = 100

        try:
            while True:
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
                total_found += batch_count
                logger.info(f"[clean_doc_vector_task] doc_id={doc_id}, batch found {batch_count} points")

                client.delete(collection_name=coll_name, points=point_ids)
                logger.info(f"[clean_doc_vector_task] doc_id={doc_id}, batch deleted ok")

                offset = next_offset
                if offset is None:
                    break
        except Exception as e:
            if "collection" in str(e).lower() and "not found" in str(e).lower():
                logger.info(f"[clean_doc_vector_task] collection {coll_name} 不存在，无向量需要清理")
                total_found = 0
            else:
                raise e

        logger.info(f"[clean_doc_vector_task] finished, doc_id={doc_id}, total_found={total_found}")
        msg = f"向量清理成功，共删除 {total_found} 个点"

        update_doc_vector_clean_status(
            db,
            doc_id,
            vector_clean_status="done",
            vector_clean_msg=msg
        )
        return {"ok": True, "doc_id": doc_id, "total_found": total_found}

    except Exception as e:
        retries = self.request.retries
        max_ret = self.max_retries
        logger.exception(f"clean vector failed doc={doc_id}, retry {retries}/{max_ret}")
        if retries >= max_ret:
            try:
                update_doc_vector_clean_status(
                    db,
                    doc_id,
                    vector_clean_status="failed",
                    vector_clean_msg=str(e)
                )
            except Exception:
                logger.exception("更新清理失败状态出错")
        raise
    finally:
        db.close()


@app.task(bind=True, queue="ingest")
def clean_deleted_doc_file_task(self):
    """定时任务：清理已经标记删除、向量清理完成的本地文件"""
    db: Session = SessionLocal()
    try:
        docs = list_deleted_docs_ready_for_file_clean(db)
        for d in docs:
            try:
                p = Path(d.file_path)
                if p.exists() and p.is_file():
                    p.unlink()
                    logger.info(f"file removed: {d.file_path}")
            except Exception as e:
                logger.exception(f"remove file error {d.file_path}")
    finally:
        db.close()
