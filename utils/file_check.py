import magic
from pathlib import Path

MIME_ALLOW = {
    "pdf": {"application/pdf"},
    "docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    },
    "txt": {"text/plain"}
}

def check_file_content(file_path: Path, suffix: str) -> bool:
    if suffix not in MIME_ALLOW:
        return False
    # 拦截空文件
    try:
        stat = file_path.stat()
        if stat.st_size == 0:
            return False
    except Exception:
        return False

    try:
        detected_mime = magic.from_file(str(file_path), mime=True)
        expect_set = MIME_ALLOW[suffix]
        if suffix == "txt":
            return any(detected_mime.startswith(expect) for expect in expect_set)
        return detected_mime in expect_set
    except Exception:
        return False
