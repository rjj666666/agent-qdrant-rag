from sentence_transformers import CrossEncoder
from config.settings import settings
from utils.logger import logger
import torch
import math

# 全局加载重排模型，只初始化一次，指定GPU
device = "cuda" if torch.cuda.is_available() else "cpu"
logger.info(f"重排模型加载设备：{device}，模型路径：{settings.RERANK_MODEL_NAME}")
rerank_model = CrossEncoder(settings.RERANK_MODEL_NAME, device=device)

def rerank_docs(query: str, docs, top_n: int = None):
    """
    对检索出来的文档做重排
    :param query: 用户查询问题
    :param docs: 原始召回的Document列表
    :param top_n: 重排后保留多少条，不传就读.env里的RERANK_TOP_N
    :return: 重排后的Document列表（相关性从高到低）
    """
    if not docs:
        logger.info("召回文档为空，跳过重排")
        return []

    top_n = top_n or settings.RERANK_TOP_N
    # 保护：防止传入过多文档压垮重排模型
    max_rerank_input = 20
    raw_docs = docs[:max_rerank_input]

    # 构造 [query, 文档内容] 配对
    pairs = [[query, doc.page_content] for doc in raw_docs]
    scores = rerank_model.predict(pairs)

    # 过滤 NaN 分数
    scored = []
    for doc, s in zip(raw_docs, scores):
        if not math.isnan(s):
            scored.append((doc, float(s)))

    # 按分数降序排序
    scored_docs = sorted(scored, key=lambda x: x[1], reverse=True)
    selected_docs = [item[0] for item in scored_docs[:top_n]]

    if scored_docs:
        best_score = scored_docs[0][1]
        worst_score = scored_docs[-1][1]
        logger.info(
            f"重排完成：原始输入 {len(raw_docs)} 条，有效打分 {len(scored)}，保留 {len(selected_docs)}，最高分={best_score:.4f}，最低分={worst_score:.4f}"
        )
    else:
        logger.warning("重排：所有文档分数无效，返回空")

    return selected_docs

__all__ = ["rerank_docs"]
