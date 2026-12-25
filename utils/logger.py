# utils/logger.py
from loguru import logger
from config.settings import settings
import sys

# 清空默认handler
logger.remove()

# 控制台输出
logger.add(
    sys.stdout,
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}",
    level="INFO"
)

# 文件日志，自动按10MB切割
logger.add(
    settings.LOG_FILE,
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}",
    level="INFO",
    rotation="10MB",
    encoding="utf-8"
)

__all__ = ["logger"]
