# download_models.py
import os
from huggingface_hub import snapshot_download

# 放在最顶部，优先生效
os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

base_dir = "./models"

# 下载 embedding 模型
snapshot_download(
    repo_id="BAAI/bge-base-zh-v1.5",
    local_dir=os.path.join(base_dir, "bge-base-zh-v1.5"),
    local_dir_use_symlinks=False,
    resume_download=True
)
# 下载 rerank 重排模型
snapshot_download(
    repo_id="BAAI/bge-reranker-base",
    local_dir=os.path.join(base_dir, "bge-reranker-base"),
    local_dir_use_symlinks=False,
    resume_download=True
)
