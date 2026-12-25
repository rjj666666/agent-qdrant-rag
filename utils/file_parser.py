from pathlib import Path
from pypdf import PdfReader
from docx import Document
import logging

logger = logging.getLogger(__name__)


def extract_text_from_file(file_path: Path, file_type: str) -> str:
    """
    给预览接口用的文本提取
    """
    ft = file_type.lower()
    if ft == "txt":
        with file_path.open("r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    elif ft == "pdf":
        reader = PdfReader(file_path)
        parts = []
        for page in reader.pages:
            text = page.extract_text()
            if text:
                parts.append(text)
        return "\n".join(parts)
    elif ft == "docx":
        doc = Document(file_path)
        parts = []
        for para in doc.paragraphs:
            if para.text.strip():
                parts.append(para.text)
        return "\n".join(parts)
    else:
        raise ValueError(f"不支持的文件类型 {file_type}")
