from celery import Celery
from kombu import Queue
from config.settings import settings

print("BROKER:", settings.CELERY_BROKER_URL)

BROKER_URL = settings.CELERY_BROKER_URL
RESULT_BACKEND = settings.CELERY_RESULT_BACKEND

app = Celery(
    "rag_ingest",
    broker=BROKER_URL,
    backend=RESULT_BACKEND,
    # 加上 clean_tasks
    include=["tasks.ingest_tasks", "tasks.clean_tasks"],
)

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=False,
    task_default_queue="default",
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    broker_transport_options={
        "visibility_timeout": 3600,
    },
    task_routes={
        "tasks.ingest_tasks.ingest_document_task": {"queue": "ingest"},
        # 删除任务也进 ingest 队列（和你现在发的一致）
        "tasks.clean_tasks.clean_doc_vector_task": {"queue": "ingest"},
    },
    task_default_retry_delay=3,
    task_max_retries=3,
)

app.conf.task_queues = (
    Queue("default"),
    Queue("ingest"),
)

if __name__ == "__main__":
    app.start()
