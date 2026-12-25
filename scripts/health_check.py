import sys
from pathlib import Path
# 把项目根目录加到路径
ROOT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT_DIR))
import os
import shutil
from pathlib import Path
import torch
from config.settings import settings
from rag.qdrant_store import init_collection, client
from llm.zhipu_llm import llm

def print_ok(msg):
    print(f"✅ [通过] {msg}")

def print_err(msg):
    print(f"❌ [失败] {msg}")

def print_warn(msg):
    print(f"⚠️ [警告] {msg}")

def check_cuda():
    print("\n==== 1. 检测GPU环境 ====")
    if torch.cuda.is_available():
        print_ok(f"CUDA可用，GPU：{torch.cuda.get_device_name(0)}")
    else:
        print_warn("CUDA不可用，将使用CPU运行，速度会很慢")

def check_model():
    print("\n==== 2. 检测Embedding模型文件 ====")
    model_path = Path(settings.EMBED_MODEL_NAME)
    if model_path.exists():
        print_ok(f"Embedding模型存在：{model_path}")
    else:
        print_err(f"Embedding模型缺失：{model_path}，请确认models目录文件完整")

def check_qdrant():
    print("\n==== 3. 检测Qdrant向量库 ====")
    try:
        init_collection()
        client.get_collection(settings.COLLECTION_NAME)
        print_ok("Qdrant连接正常，集合初始化成功")
    except Exception as e:
        print_err(f"Qdrant异常: {str(e)}")

def check_llm():
    print("\n==== 4. 检测LLM大模型连通性 ====")
    try:
        resp = llm.invoke("你好，简短回复")
        print_ok(f"LLM连通正常，返回：{resp.content[:20]}...")
    except Exception as e:
        print_err(f"LLM调用失败，请检查KEY、网络、额度：{str(e)}")

def check_dir():
    print("\n==== 5. 检测业务目录权限 ====")
    dir_list = [
        Path(settings.QDRANT_LOCAL_PATH).parent,
        Path(settings.KNOWLEDGE_DIR),
        Path(settings.AUDIT_LOG_PATH).parent
    ]
    for d in dir_list:
        d.mkdir(exist_ok=True)
        if os.access(d, os.W_OK):
            print_ok(f"目录可写：{d}")
        else:
            print_err(f"目录无写入权限：{d}")

def check_disk():
    print("\n==== 6. 检测磁盘剩余空间 ====")
    stat = shutil.disk_usage(".")
    free_gb = stat.free / 1024 / 1024 / 1024
    if free_gb > 5:
        print_ok(f"剩余空间 {free_gb:.2f} GB")
    else:
        print_warn(f"剩余空间不足 {free_gb:.2f} GB，建议至少预留5GB以上")

if __name__ == "__main__":
    print("==== 私有化Agent 环境自检工具 ====")
    check_cuda()
    check_model()
    check_qdrant()
    check_llm()
    check_dir()
    check_disk()
    print("\n==== 自检完成 ====")
