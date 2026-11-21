"""Celery поверх RabbitMQ. Результат и статус — в PostgreSQL, result backend не нужен.

Запуск воркера: celery -A app.jobs.celery_app worker --pool=solo -Q solve
"""
import logging

from celery import Celery
from celery.signals import worker_init

from app.config import settings

celery_app = Celery("soil_planner", broker=settings.celery_broker_url,
                    include=["app.jobs.tasks"])
celery_app.conf.update(
    task_ignore_result=True,
    task_acks_late=True,               # ACK после выполнения, а не при получении
    task_reject_on_worker_lost=True,   # процесс умер → не подтверждать, брокер выдаст снова
    worker_prefetch_multiplier=1,      # не забирать лишние сообщения
    task_default_queue="solve",        # durable-очередь, persistent-сообщения (умолчания Celery)
    task_serializer="json",
    accept_content=["json"],
    broker_connection_retry_on_startup=True,
    worker_hijack_root_logger=False,
)


@worker_init.connect
def _on_worker_init(**_):
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from app.jobs import db
    db.migrate()
