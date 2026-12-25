from pydantic_settings import BaseSettings
from pathlib import Path

class Settings(BaseSettings):
    # LLM 智谱
    OPENAI_API_KEY: str
    OPENAI_BASE_URL: str
    MODEL_NAME: str
    LLM_TEMPERATURE: float = 0.1

    # Embedding & Rerank
    EMBED_MODEL_NAME: str
    RERANK_MODEL_NAME: str
    RERANK_TOP_N: int = 3

    # Qdrant 双模式配置
    QDRANT_MODE: str
    QDRANT_LOCAL_PATH: Path
    QDRANT_SERVER_URL: str
    QDRANT_SERVER_API_KEY: str = ""
    COLLECTION_NAME: str

    # 知识库
    KNOWLEDGE_DIR: Path

    # 文本切片
    CHUNK_SIZE: int = 512
    CHUNK_OVERLAP: int = 80

    # 日志
    LOG_FILE: Path
    AUDIT_LOG_PATH: Path

    # JWT
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Celery 复用同一个 redis
    CELERY_BROKER_URL: str = ""
    CELERY_RESULT_BACKEND: str = ""

    # 限流
    CHAT_RATE_LIMIT: str
    UPLOAD_RATE_LIMIT: str
    RATE_LIMIT_RETRY: str

    LOGIN_RATE_LIMIT: str
    REGISTER_RATE_LIMIT: str

    LOGIN_FAIL_MAX: int
    LOGIN_FAIL_LOCK_SECONDS: int

    DOC_AUDIT_LIST_RATE_LIMIT: str
    DOC_AUDIT_ACTION_RATE_LIMIT: str
    DOC_AUDIT_EXPORT_RATE_LIMIT: str

    RETRY_INGEST_RATE_LIMIT: str
    BATCH_TEAM_RETRY_RATE_LIMIT: str
    BATCH_PERSONAL_RETRY_RATE_LIMIT: str
    MAX_BATCH_RETRY_COUNT: int

    DOC_LIST_RATE_LIMIT: str
    DOC_AUDIT_RATE_LIMIT: str
    DOC_REVECTOR_RATE_LIMIT: str
    DOC_DELETE_RATE_LIMIT: str
    DOC_DOWNLOAD_RATE_LIMIT: str
    MAX_DOC_LIST_LIMIT: int
    UPLOAD_DIR: Path

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

    def model_post_init(self, __context):
        # 自动把 celery 指向 redis，也允许 .env 覆盖
        if not self.CELERY_BROKER_URL:
            self.CELERY_BROKER_URL = self.REDIS_URL
        if not self.CELERY_RESULT_BACKEND:
            self.CELERY_RESULT_BACKEND = self.REDIS_URL

settings = Settings()
