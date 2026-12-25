import os
from pathlib import Path
from rag import load_txt_file, load_pdf_file, init_knowledge
from utils import logger
from config.settings import settings

def load_all_knowledge():
    all_docs = []
    # 改用 KNOWLEDGE_DIR，和.env保持一致
    knowledge_dir = Path(settings.KNOWLEDGE_DIR)
    if not knowledge_dir.exists():
        logger.warning(f"知识库目录不存在，自动创建：{knowledge_dir}")
        knowledge_dir.mkdir(parents=True, exist_ok=True)
        return all_docs

    for fname in os.listdir(knowledge_dir):
        fp = os.path.join(knowledge_dir, fname)
        # 跳过子文件夹，只读取文件
        if not os.path.isfile(fp):
            continue
        if fname.lower().endswith(".txt"):
            logger.info(f"正在加载txt文件：{fname}")
            docs = load_txt_file(fp)
            all_docs.extend(docs)
        elif fname.lower().endswith(".pdf"):
            logger.info(f"正在加载pdf文件：{fname}")
            docs = load_pdf_file(fp)
            all_docs.extend(docs)
    return all_docs

if __name__ == "__main__":
    try:
        docs = load_all_knowledge()
        if not docs:
            logger.warning("⚠️ data/knowledge 里面没有txt/pdf文件！请放入文档后重新入库")
        else:
            init_knowledge(docs)
            logger.info("✅ 知识库入库完成！")
    except Exception as e:
        logger.error(f"❌ 知识库入库失败：{str(e)}", exc_info=True)
