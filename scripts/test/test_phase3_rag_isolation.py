import uuid
from pathlib import Path
from db.crud import get_db, create_document, list_docs_by_team, delete_doc_with_vector_clean
from rag.qdrant_store import delete_team_collection, ingest_document_chunks, delete_doc_chunks, search_docs
from rag.loader import load_file
from rag.splitter import split_docs
from utils.logger import logger

delete_team_collection("team-a")

def test_rag_team_isolation():
    """
    Phase3 RAG隔离自测
    Case1：team-a上传文档，team-b检索无法命中
    Case2：删除文档，DB软删 + Qdrant向量清除
    """
    db = next(get_db())

    # 1. 准备两个隔离团队
    team_a_id = "team-a"
    team_b_id = "team-b"
    test_query = "测试文档里面的内容"

    # ------------------------------
    # Case 1：团队A上传文档
    # ------------------------------
    doc_id_a = str(uuid.uuid4())
    # 【你这里换成你本地一个测试txt/pdf/docx文件路径】
    test_file_path = "./test_demo.txt"
    fp = Path(test_file_path)

    # 加载 + 分片
    raw_docs = load_file(fp)
    chunks = split_docs(raw_docs)
    logger.info(f"team-a 加载分片数量: {len(chunks)}")

    # 写入向量库（keeper_team-a）
    ingest_document_chunks(team_id=team_a_id, doc_id=doc_id_a, chunks=chunks)

    # sqlite新增文档记录
    create_document(
        db=db,
        doc_id=doc_id_a,
        team_id=team_a_id,
        file_name=fp.name,
        file_type=fp.suffix.lower(),
        file_path=str(fp),
        chunk_count=len(chunks)
    )

    # ✅ 团队A自己检索：应当召回结果
    res_a = search_docs(team_id=team_a_id, query=test_query, top_k=3)
    logger.info(f"【team-a检索】命中切片数量：{len(res_a)}")
    assert len(res_a) > 0, "team-a 检索自己上传文档，应该能查到！"

    # ✅ 团队B检索相同问题：**必须返回空**（隔离校验核心）
    res_b = search_docs(team_id=team_b_id, query=test_query, top_k=3)
    logger.info(f"【team-b检索同一个问题】命中切片数量：{len(res_b)}")
    assert len(res_b) == 0, "越权风险！team-b不应该看到team-a文档！"
    logger.info("✅ 团队隔离校验通过：跨团队检索隔离生效")

    # ------------------------------
    # Case2：删除文档流程校验
    # ------------------------------
    # crud删除：DB软删除 + 调用qdrant删除
    delete_doc_with_vector_clean(
        db=db,
        doc_id=doc_id_a,
        qdrant_delete_func=lambda doc_id, tid: delete_doc_chunks(team_id=tid, doc_id=doc_id)
    )

    # 校验sqlite：list_docs_by_team 查team-a，这条文档消失
    doc_list_after_del = list_docs_by_team(db=db, team_id=team_a_id)
    id_list = [d.doc_id for d in doc_list_after_del]
    assert doc_id_a not in id_list, "DB软删除失败，文档还在列表"
    logger.info("✅ SQLite文档软删除成功，列表看不到该文档")

    # 校验Qdrant向量已经清除：team-a再次检索，内容消失
    res_after_delete = search_docs(team_id=team_a_id, query=test_query, top_k=3)
    logger.info(f"【team-a 删除后检索】命中切片数量：{len(res_after_delete)}")
    assert len(res_after_delete) == 0, "Qdrant向量没有清理干净！"
    logger.info("✅ Qdrant向量分片清理成功")

    logger.info("🎉🎉 Phase3 全部自测用例通过！租户隔离+文档删除闭环正常")
    db.close()


if __name__ == "__main__":
    test_rag_team_isolation()
