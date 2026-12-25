from rag.qdrant_store import search_docs
from rag.rerank import rerank_docs

def test_query():
    query = "这个Agent是什么功能？"
    # 向量粗召回
    raw = search_docs(query, top_k=5)
    print(f"向量召回结果：{len(raw)} 条")
    # 重排精排
    final = rerank_docs(query, raw)
    print(f"重排之后：{len(final)} 条")
    for idx, doc in enumerate(final):
        print(f"\n===== 第{idx+1}条 =====")
        print(doc.page_content)

if __name__ == "__main__":
    test_query()
