import warnings
import uuid
from langchain_core._api.deprecation import LangChainDeprecationWarning
warnings.filterwarnings("ignore", category=LangChainDeprecationWarning)
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue
from langchain_core.documents import Document
from rag.rerank import rerank_docs
from config.settings import settings
from utils.logger import logger
import requests
from config.constants import KnowledgeType

# 统一调用本地 emb 服务
EMB_URL = "http://127.0.0.1:8080/embed"


def embed_texts(texts: list[str]) -> list[list[float]]:
    resp = requests.post(EMB_URL, json={"inputs": texts}, timeout=60)
    resp.raise_for_status()
    return resp.json()["embeddings"]


def get_embedding(text: str) -> list[float]:
    return embed_texts([text])[0]


# 初始化Qdrant客户端
try:
    if settings.QDRANT_MODE == "local":
        client = QdrantClient(path=str(settings.QDRANT_LOCAL_PATH))
    else:
        client = QdrantClient(url=settings.QDRANT_SERVER_URL, api_key=settings.QDRANT_SERVER_API_KEY)
    logger.info("Qdrant 客户端连接成功")
except Exception as e:
    logger.error(f"Qdrant 客户端初始化失败：{str(e)}")
    raise RuntimeError("向量库连接失败，请检查路径或Qdrant服务") from e


def get_collection_name(knowledge_type: KnowledgeType, team_id: str | None, owner_user_id: str | None) -> str:
    """
    区分个人 / 团队集合
    - 团队：keeper_{team_id}
    - 个人：personal_{owner_user_id}
    """
    if knowledge_type == KnowledgeType.PERSONAL:
        if not owner_user_id:
            raise ValueError("个人知识库 owner_user_id 不能为空")
        normalized_uid = owner_user_id.replace("_", "-")
        return f"personal_{normalized_uid}"
    else:
        if not team_id:
            raise ValueError("团队知识库必须传入 team_id")
        normalized_tid = team_id.replace("_", "-")
        return f"keeper_{normalized_tid}"


def ensure_collection(knowledge_type: KnowledgeType, team_id: str | None, owner_user_id: str):
    coll_name = get_collection_name(knowledge_type, team_id, owner_user_id)
    try:
        collections = client.get_collections().collections
        coll_names = [c.name for c in collections]
        if coll_name not in coll_names:
            client.create_collection(
                collection_name=coll_name,
                vectors_config=VectorParams(size=768, distance=Distance.COSINE)
            )
            logger.info(f"新建向量集合: {coll_name}")
        else:
            logger.info(f"集合已存在: {coll_name}")
    except Exception as e:
        if "already exists" in str(e):
            logger.info(f"集合 {coll_name} 已由其他 worker 提前创建，跳过")
            return
        logger.error(f"初始化集合 {coll_name} 失败：{str(e)}")
        raise


def ingest_document_chunks(
    knowledge_type: KnowledgeType,
    team_id: str | None,
    owner_user_id: str,
    doc_id: str,
    kb_id: str,
    chunks: list[Document]
):
    if not chunks:
        logger.warning(f"doc_id={doc_id} 分片为空，跳过入库")
        return

    ensure_collection(knowledge_type, team_id, owner_user_id)
    coll_name = get_collection_name(knowledge_type, team_id, owner_user_id)

    valid_points = []
    skip_empty = 0

    for d in chunks:
        text = d.page_content.strip()
        if not text:
            skip_empty += 1
            logger.warning("发现空文本切片，跳过")
            continue

        d.metadata["knowledge_type"] = knowledge_type.value
        d.metadata["team_id"] = team_id
        d.metadata["owner_user_id"] = owner_user_id
        d.metadata["doc_id"] = doc_id
        d.metadata["kb_id"] = kb_id

        valid_points.append({
            "text": text,
            "metadata": d.metadata
        })

    if not valid_points:
        logger.info(f"doc={doc_id}｜空切片{skip_empty}，无向量待新增")
        return

    texts = [p["text"] for p in valid_points]
    metas = [p["metadata"] for p in valid_points]
    vectors = embed_texts(texts)

    points = []
    for idx, vec in enumerate(vectors):
        payload = {
            "text": texts[idx],
            "metadata": metas[idx]
        }
        point_id = uuid.uuid4().int & 0x7FFFFFFF
        points.append(PointStruct(id=point_id, vector=vec, payload=payload))

    client.upsert(collection_name=coll_name, points=points)
    logger.info(f"✅ ingest doc={doc_id}, kb={kb_id} 新增向量{len(points)}｜空{skip_empty}")


def delete_doc_chunks(
    knowledge_type: KnowledgeType,
    team_id: str | None,
    owner_user_id: str,
    doc_id: str
):
    ensure_collection(knowledge_type, team_id, owner_user_id)
    coll_name = get_collection_name(knowledge_type, team_id, owner_user_id)
    logger.info(f"[删除调试] 集合={coll_name}, 目标doc_id={doc_id}")

    filter_cond = Filter(
        must=[
            FieldCondition(key="metadata.doc_id", match=MatchValue(value=doc_id))
        ]
    )

    total_hits = 0
    scroll_point = None
    batch_limit = 1000

    while True:
        hits, scroll_point = client.scroll(
            collection_name=coll_name,
            scroll_filter=filter_cond,
            limit=batch_limit,
            offset=scroll_point
        )
        batch_count = len(hits)
        total_hits += batch_count
        if batch_count == 0:
            break
        logger.info(f"[删除调试] 本轮滚动匹配 {batch_count} 条")
        if scroll_point is None:
            break

    logger.info(f"[删除调试] doc_id={doc_id} 合计匹配向量数量：{total_hits}")

    if total_hits == 0:
        logger.warning(f"[删除调试] 集合 {coll_name} 中没有找到 doc_id={doc_id} 的向量，跳过删除")
        return

    client.delete(
        collection_name=coll_name,
        points_selector={"filter": filter_cond}
    )
    logger.info(f"🗑️ delete doc={doc_id}，已清除合计 {total_hits} 条向量分片")


def insert_docs(
    knowledge_type: KnowledgeType,
    team_id: str | None,
    owner_user_id: str,
    kb_id: str,
    docs: list[Document]
):
    if not docs:
        logger.warning("传入文档列表为空，跳过入库")
        return
    ensure_collection(knowledge_type, team_id, owner_user_id)
    coll_name = get_collection_name(knowledge_type, team_id, owner_user_id)

    valid_points = []
    skip_empty = 0

    for d in docs:
        text = d.page_content.strip()
        if not text:
            skip_empty += 1
            logger.warning("发现空文本切片，跳过")
            continue

        d.metadata["knowledge_type"] = knowledge_type.value
        d.metadata["team_id"] = team_id
        d.metadata["owner_user_id"] = owner_user_id
        d.metadata["kb_id"] = kb_id

        valid_points.append({
            "text": text,
            "metadata": d.metadata
        })

    if not valid_points:
        logger.info(f"本次入库：空切片{skip_empty}条，无新增数据")
        return

    texts = [p["text"] for p in valid_points]
    metas = [p["metadata"] for p in valid_points]
    vectors = embed_texts(texts)

    points = []
    for idx, vec in enumerate(vectors):
        payload = {
            "text": texts[idx],
            "metadata": metas[idx]
        }
        point_id = uuid.uuid4().int & 0x7FFFFFFF
        points.append(PointStruct(id=point_id, vector=vec, payload=payload))

    client.upsert(collection_name=coll_name, points=points)
    logger.info(f"入库成功 kb={kb_id}，新增 {len(points)} 条切片｜空切片跳过{skip_empty}")


def search_docs(
    knowledge_type: KnowledgeType,
    team_id: str | None,
    owner_user_id: str,
    query: str,
    kb_id: str | None = None,
    top_k: int = 5
) -> list[Document]:
    ensure_collection(knowledge_type, team_id, owner_user_id)
    coll_name = get_collection_name(knowledge_type, team_id, owner_user_id)
    try:
        vec = get_embedding(query)
        must_clauses = []

        if knowledge_type == KnowledgeType.PERSONAL:
            must_clauses.append(
                FieldCondition(key="metadata.owner_user_id", match=MatchValue(value=owner_user_id))
            )

        if kb_id:
            must_clauses.append(
                FieldCondition(key="metadata.kb_id", match=MatchValue(value=kb_id))
            )

        filter_cond = Filter(must=must_clauses) if must_clauses else None

        res = client.search(
            collection_name=coll_name,
            query_vector=vec,
            limit=top_k,
            query_filter=filter_cond
        )
        out_docs = []
        for hit in res:
            if hit.payload and "text" in hit.payload:
                page_text = hit.payload["text"]
                meta_raw = hit.payload.get("metadata", {})
                meta = dict(meta_raw)
                doc = Document(page_content=page_text, metadata=meta)
                out_docs.append(doc)
        if out_docs:
            out_docs = rerank_docs(query, out_docs, top_n=settings.RERANK_TOP_N)
        return out_docs
    except Exception as e:
        logger.error(f"向量检索失败：{str(e)}", exc_info=True)
        return []


# 管理员注销团队专用：清空整个团队向量集合
def delete_team_collection(team_id: str):
    coll_name = get_collection_name(KnowledgeType.TEAM, team_id=team_id, owner_user_id=None)
    client.delete_collection(coll_name)
    logger.warning(f"已删除团队知识库 {coll_name}")

def delete_kb_chunks(
    knowledge_type: KnowledgeType,
    team_id: str | None,
    owner_user_id: str,
    kb_id: str
):
    """
    删除某个知识库下全部向量（按 metadata.kb_id 过滤）
    """
    ensure_collection(knowledge_type, team_id, owner_user_id)
    coll_name = get_collection_name(knowledge_type, team_id, owner_user_id)
    logger.info(f"[删除KB调试] 集合={coll_name}, 目标 kb_id={kb_id}")

    filter_cond = Filter(
        must=[
            FieldCondition(key="metadata.kb_id", match=MatchValue(value=kb_id))
        ]
    )

    total_hits = 0
    scroll_point = None
    batch_limit = 1000

    while True:
        hits, scroll_point = client.scroll(
            collection_name=coll_name,
            scroll_filter=filter_cond,
            limit=batch_limit,
            offset=scroll_point
        )
        batch_count = len(hits)
        total_hits += batch_count
        if batch_count == 0:
            break
        logger.info(f"[删除KB调试] 本轮滚动匹配 {batch_count} 条")
        if scroll_point is None:
            break

    logger.info(f"[删除KB调试] kb_id={kb_id} 合计匹配向量数量：{total_hits}")

    if total_hits == 0:
        logger.warning(f"[删除KB调试] 集合 {coll_name} 中没有找到 kb_id={kb_id} 的向量，跳过删除")
        return

    client.delete(
        collection_name=coll_name,
        points_selector={"filter": filter_cond}
    )
    logger.info(f"🗑️ delete kb={kb_id}，已清除合计 {total_hits} 条向量分片")


__all__ = [
    "ensure_collection",
    "insert_docs",
    "search_docs",
    "delete_team_collection",
    "ingest_document_chunks",
    "delete_doc_chunks",
    "delete_kb_chunks"
]
