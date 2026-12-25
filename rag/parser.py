# rag/parser.py
from utils.logger import logger

def parse_file_to_chunks(file_path: str, file_type: str):
    """
    MVP简易解析，你后续可以替换成langchain的PyPDFLoader/DocxLoader
    返回格式： [{"content":"xxx", "doc_name":"xxx"}]
    """
    chunks = []
    if file_type == "txt":
        with open(file_path, "r", encoding="utf-8") as f:
            text = f.read()
        # 简单分片
        seg_size = 800
        for i in range(0, len(text), seg_size):
            chunks.append({"content": text[i:i+seg_size]})
    # pdf、docx 你自己接入loader
    logger.info(f"parse file {file_path}, chunk count {len(chunks)}")
    return chunks
