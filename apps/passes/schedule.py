from celery.schedules import crontab

EXPIRE_OVERDUE_PASSES_TASK = "apps.passes.tasks.expire_overdue_passes"
EXPIRE_OVERDUE_PASSES_ENTRY = "passes-expire-overdue-passes"
EXPIRE_AT_MINUTE = 5

BEAT_SCHEDULE = {
    EXPIRE_OVERDUE_PASSES_ENTRY: {
        "task": EXPIRE_OVERDUE_PASSES_TASK,
        "schedule": crontab(minute=EXPIRE_AT_MINUTE),
    },
}
