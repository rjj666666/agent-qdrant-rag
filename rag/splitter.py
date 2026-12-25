from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from config.settings import settings
from utils.logger import logger


def split_docs(docs: list[Document]) -> list[Document]:
    """
    对Document列表递归切分，适配中文文档
    参数从 .env / settings 读取，交付时客户直接改配置文件即可
    """
    if not docs:
        return []

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.CHUNK_SIZE,
        chunk_overlap=settings.CHUNK_OVERLAP,
        # 中文优先换行、句号、逗号，再空格，最后兜底
        separators=["\n\n", "\n", "。", "，", "；", " ", ""],
        length_function=len
    )
    raw_chunks = splitter.split_documents(docs)

    # 兜底：过滤切分出来的空文本分片
    chunks: list[Document] = []
    for c in raw_chunks:
        if c.page_content.strip():
            chunks.append(c)
        else:
            logger.warning("分片产生空文本，丢弃")

    logger.info(
        f"文档切分完成：原始{len(docs)}篇，切分后有效切片{len(chunks)}条 "
        f"| chunk_size={settings.CHUNK_SIZE}, overlap={settings.CHUNK_OVERLAP}"
    )
    return chunks


__all__ = ["split_docs"]
