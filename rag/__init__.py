from .loader import load_txt_file, load_pdf_file
from .splitter import split_docs
from .qdrant_store import ensure_collection, insert_docs, search_docs

from .rerank import rerank_docs

def init_knowledge(docs):
    # 新增：先切分，再入库
    chunk_docs = split_docs(docs)
    ensure_collection()
    insert_docs(chunk_docs)

__all__ = [
    "load_txt_file",
    "load_pdf_file",
    "split_docs",
    "init_knowledge",
    "search_docs",
    "rerank_docs"
]
