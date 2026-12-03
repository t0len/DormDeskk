import os

from celery import Celery

CELERY_APP_NAME = "dormdesk"
DJANGO_SETTINGS_MODULE = "settings.env.local"

os.environ.setdefault("DJANGO_SETTINGS_MODULE", DJANGO_SETTINGS_MODULE)

app = Celery(CELERY_APP_NAME)
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
