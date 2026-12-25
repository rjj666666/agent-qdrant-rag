# scripts/doc_file_checker.py
"""
文档文件巡检脚本
扫描所有未删除文档，本地文件不存在则自动标记 is_deleted=True
适合定时任务 cron / task scheduler 执行
"""
import sys
from pathlib import Path
from sqlalchemy.orm import Session

# 项目根目录导入适配，按你实际结构调整
sys.path.insert(0, str(Path(__file__).parent.parent))

from db.crud import get_db
from db.models import Document
from utils.logger import logger


def check_missing_doc_files():
    db: Session = next(get_db())
    try:
        # 只检查当前业务有效的文档
        docs = db.query(Document).filter(Document.is_deleted == False).all()
        count_marked = 0

        for doc in docs:
            # 假设你的文档实体里存的是 file_path，按需改成你自己的字段
            fp = Path(doc.file_path)
            if not fp.exists():
                logger.warning(f"文件丢失，标记软删除 | doc_id={doc.doc_id}, path={doc.file_path}")
                doc.is_deleted = True
                count_marked += 1

        db.commit()
        logger.info(f"巡检完成，本次一共标记 {count_marked} 条丢失文件的文档")

    except Exception as e:
        logger.exception("巡检异常失败")
        db.rollback()
    finally:
        db.close()


if __name__ == "__main__":
    check_missing_doc_files()
