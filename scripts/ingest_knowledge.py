import os
from langchain_core.documents import Document
from rag.qdrant_store import insert_docs
from utils.logger import logger

# ========== 配置 ==========
KNOWLEDGE_DIR = "./data/knowledge"
TARGET_TEAM_ID = "team-001"  # 文档归属哪个团队
CHUNK_SIZE = 500
CHUNK_OVERLAP = 80
# ===========================

def split_text(text: str, chunk_size=500, overlap=80):
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        chunks.append(chunk)
        start = end - overlap
    return chunks

def ingest_folder(team_id: str):
    all_docs = []
    for fname in os.listdir(KNOWLEDGE_DIR):
        if not fname.endswith(".txt"):
            continue
        fpath = os.path.join(KNOWLEDGE_DIR, fname)
        logger.info(f"读取文件：{fname}")
        with open(fpath, "r", encoding="utf-8") as f:
            content = f.read()
        chunks = split_text(content, CHUNK_SIZE, CHUNK_OVERLAP)
        for idx, chunk in enumerate(chunks):
            doc = Document(
                page_content=chunk,
                metadata={
                    "source": fname,
                    "chunk_idx": idx
                }
            )
            all_docs.append(doc)
    logger.info(f"一共生成 {len(all_docs)} 个切片，准备入库 team={team_id}")
    insert_docs(team_id=team_id, docs=all_docs)
    logger.info("✅ 全部文档入库完成！")

if __name__ == "__main__":
    ingest_folder(TARGET_TEAM_ID)
