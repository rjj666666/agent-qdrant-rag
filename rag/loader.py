from pathlib import Path
from langchain_community.document_loaders import TextLoader, PyPDFLoader
from langchain_core.documents import Document
from docx import Document as DocxDocument
from utils.logger import logger


def load_txt_file(file_path: str | Path) -> list[Document]:
    """加载txt文档"""
    try:
        loader = TextLoader(str(file_path), encoding="utf-8")
        docs = loader.load()
        valid_docs = []
        for doc in docs:
            content = doc.page_content.strip()
            if not content:
                logger.warning(f"txt文件【{file_path}】存在空内容片段，跳过")
                continue
            valid_docs.append(doc)
        logger.info(f"加载txt成功：{file_path}，有效文档数：{len(valid_docs)}（原始：{len(docs)}）")
        return valid_docs
    except Exception as e:
        logger.error(f"加载txt失败 {file_path}: {str(e)}")
        return []


def load_pdf_file(file_path: str | Path) -> list[Document]:
    """加载pdf文档（pdfplumber，比PyPDFLoader文本效果更好）"""
    try:
        import pdfplumber
        valid_docs = []
        with pdfplumber.open(str(file_path)) as pdf:
            for page_idx, page in enumerate(pdf.pages, start=1):
                page_text = page.extract_text() or ""
                content = page_text.strip()
                if not content:
                    logger.warning(f"pdf文件【{file_path}】第{page_idx}页空白，跳过该页")
                    continue
                meta = {
                    "source": str(file_path),
                    "page": page_idx
                }
                valid_docs.append(Document(page_content=content, metadata=meta))
        logger.info(f"加载pdf成功：{file_path}，有效文档数：{len(valid_docs)}")
        return valid_docs
    except Exception as e:
        logger.error(f"加载pdf失败 {file_path}: {str(e)}，可能是加密/损坏PDF")
        return []


def load_docx_file(file_path: str | Path) -> list[Document]:
    """加载docx文档（python-docx）"""
    try:
        doc = DocxDocument(str(file_path))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        full_text = "\n".join(paragraphs)
        if not full_text:
            logger.warning(f"docx文件【{file_path}】无有效文本")
            return []
        meta = {"source": str(file_path)}
        return [Document(page_content=full_text, metadata=meta)]
    except Exception as e:
        logger.error(f"加载docx失败 {file_path}: {str(e)}")
        return []


def load_file(file_path: str | Path) -> list[Document]:
    """
    ✅ 统一入口函数，MVP上传直接调用这个
    自动根据后缀选择解析器：.txt / .pdf / .docx
    """
    fp = Path(file_path)
    suffix = fp.suffix.lower()
    if suffix == ".txt":
        return load_txt_file(fp)
    elif suffix == ".pdf":
        return load_pdf_file(fp)
    elif suffix == ".docx":
        return load_docx_file(fp)
    else:
        logger.error(f"不支持的文件类型：{suffix}，文件：{file_path}")
        return []


__all__ = ["load_txt_file", "load_pdf_file", "load_docx_file", "load_file"]
