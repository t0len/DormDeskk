from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class UserConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.users"
    verbose_name = _("Users")

    def ready(self) -> None:
        from django.conf import settings

        from apps.users.constants import (
            PROFILE_REMINDER_INTERVAL_SECONDS,
            REMIND_STUDENTS_SCHEDULE_NAME,
            REMIND_STUDENTS_TASK,
        )

        schedule = dict(settings.CELERY_BEAT_SCHEDULE)
        schedule[REMIND_STUDENTS_SCHEDULE_NAME] = {
            "task": REMIND_STUDENTS_TASK,
            "schedule": PROFILE_REMINDER_INTERVAL_SECONDS,
        }
        settings.CELERY_BEAT_SCHEDULE = schedule
        from settings.celery import app

        app.conf.task_always_eager = getattr(
            settings, "CELERY_TASK_ALWAYS_EAGER", False
        )
        app.conf.task_eager_propagates = getattr(
            settings,
            "CELERY_TASK_EAGER_PROPAGATES",
            False,
        )
        app.conf.beat_schedule = schedule
