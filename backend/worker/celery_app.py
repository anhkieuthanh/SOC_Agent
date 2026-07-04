import os
from celery import Celery
from dotenv import load_dotenv

# Tìm đường dẫn .env ở thư mục gốc và nạp cấu hình
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(ROOT_DIR, '.env'))

redis_url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")

celery_app = Celery(
    "backend_worker",
    broker=redis_url,
    backend=redis_url,
    include=["backend.worker.tasks"]
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    worker_prefetch_multiplier=1,  # Pre-fetch 1 task một lúc để tránh nghẽn khi chạy song song
)

from celery.schedules import crontab

celery_app.conf.beat_schedule = {
    "daily-document-reconciliation": {
        "task": "backend.worker.tasks.reconcile_documents_task",
        "schedule": crontab(hour=2, minute=0),
    },
    "reactivate-llamaparse-keys": {
        "task": "backend.worker.tasks.reactivate_keys_task",
        "schedule": 300.0,
    }
}

