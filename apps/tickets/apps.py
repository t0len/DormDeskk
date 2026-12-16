from django.apps import AppConfig
from django.conf import settings
from django.utils.translation import gettext_lazy as _


class TicketConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.tickets"
    verbose_name = _("Repairs")

    def ready(self) -> None:
        from settings.celery import app

        schedule = dict(settings.CELERY_BEAT_SCHEDULE)
        schedule["ticket-escalate-stale"] = {
            "task": "apps.tickets.tasks.escalate_stale_tickets",
            "schedule": 15 * 60,
        }
        settings.CELERY_BEAT_SCHEDULE = schedule
        app.conf.beat_schedule = schedule
