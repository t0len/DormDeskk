from datetime import time

from django.db import models
from django.utils.translation import pgettext_lazy

MAX_FUTURE_PASSES = 2
DAY_PASS_START = time(8, 0)
DAY_PASS_END = time(22, 0)
TIME_DISPLAY_FORMAT = "%H:%M"

GUEST_NAME_MAX_LENGTH = 255
DOCUMENT_NUMBER_MAX_LENGTH = 100
CHOICE_MAX_LENGTH = 20
COMMENT_MAX_LENGTH = 1000
REJECTION_REASON_MAX_LENGTH = 1000


class PassType(models.TextChoices):
    DAY = "day", pgettext_lazy("guest pass", "Day")
    OVERNIGHT = "overnight", pgettext_lazy("guest pass", "Overnight")


class PassStatus(models.TextChoices):
    PENDING = "pending", pgettext_lazy("guest pass", "Pending")
    APPROVED = "approved", pgettext_lazy("guest pass", "Approved")
    REJECTED = "rejected", pgettext_lazy("guest pass", "Rejected")
    CANCELLED = "cancelled", pgettext_lazy("guest pass", "Cancelled")
    EXPIRED = "expired", pgettext_lazy("guest pass", "Expired")


ACTIVE_PASS_STATUSES = frozenset({PassStatus.PENDING, PassStatus.APPROVED})

REJECTABLE_STATUSES = frozenset({PassStatus.PENDING, PassStatus.APPROVED})

PASSES_KEY_PREFIX = "passes"
BUILDING_KEY_PART = "building"
TODAY_KEY_PART = "today"
TODAY_CACHE_TTL_SECONDS = 10 * 60
CACHE_DATE_FIELD = "date"
CACHE_ROWS_FIELD = "passes"

NOTIFY_STUDENT_PASS_DECISION_TASK = "apps.passes.tasks.notify_student_pass_decision"
NOTIFY_SECURITY_APPROVED_PASS_TASK = "apps.passes.tasks.notify_security_approved_pass"
NOTIFY_SECURITY_DAYS_AHEAD = 1

PASS_CREATE_RATE_LIMIT = 5
PASS_UPDATE_RATE_LIMIT = 10

PASSES_PAGE_SIZE = 10
PASSES_MAX_PAGE_SIZE = 50
PAGE_SIZE_QUERY_PARAM = "page_size"

SEED_PASSES_PER_RESIDENCY = 5
SEED_DOCUMENT_PREFIX = "SEED-"
