# utils/audit_log.py
from config.settings import settings
import datetime
import csv
from pathlib import Path

def write_audit_log(thread_id: str, node_name: str, tool_name: str, tool_args: dict, user_approve: bool, remark: str = ""):
    """
    写入审批审计日志
    :param thread_id: 会话id
    :param node_name: 当前节点名称
    :param tool_name: 即将调用的工具名
    :param tool_args: 工具入参
    :param user_approve: True=同意，False=拒绝
    :param remark: 备注
    """
    time_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    record = {
        "time": time_str,
        "thread_id": thread_id,
        "node_name": node_name,
        "tool_name": tool_name,
        "tool_args": str(tool_args),
        "user_approve": user_approve,
        "remark": remark
    }
    # 文本日志（原有逻辑）
    log_path = Path(settings.AUDIT_LOG_PATH)
    log_path.parent.mkdir(exist_ok=True)
    line = (
        f"[{time_str}] | thread_id:{thread_id} | node:{node_name} | tool:{tool_name} "
        f"| args:{tool_args} | approve:{user_approve} | remark:{remark}\n"
    )
    with open(settings.AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line)

        
    # CSV日志，和文本同目录
    csv_path = log_path.with_suffix(".csv")
    header = ["time", "thread_id", "node_name", "tool_name", "tool_args", "user_approve", "remark"]
    file_exists = csv_path.exists()
    with open(csv_path, "a", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        if not file_exists:
            writer.writeheader()
        writer.writerow(record)
    return line

def write_chat_log(thread_id: str, content: str):
    """新增：用户对话日志，记录用户提问"""
    time_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    chat_log_path = Path(settings.AUDIT_LOG_PATH).with_name("chat_log.txt")
    chat_log_path.parent.mkdir(exist_ok=True)
    line = f"[{time_str}] | thread_id:{thread_id} | user_query:{content}\n"
    with open(chat_log_path, "a", encoding="utf-8") as f:
        f.write(line)
__all__ = ["write_audit_log","write_chat_log"]
