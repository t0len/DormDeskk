from django.db import models
from django.utils.translation import gettext_lazy as _

TITLE_MAXIMUM_LENGTH = 100
CONSTANTS_MAXIMUM_LENGTH = 20
TICKET_COMMENT_MAXIMUM_LENGTH = 200


class TicketCategory(models.TextChoices):
    PLUMBING = "plumbing", _("Plumbing")
    ELECTRICITY = "electricity", _("Electrical")
    FURNITURE = "furniture", _("Furniture")
    INTERNET = "internet", _("Internet")
    OTHER = "other", _("Other")


class TicketPriority(models.TextChoices):
    LOW = "low", _("Low")
    MEDIUM = "medium", _("Medium")
    HIGH = "high", _("High")


class TicketStatus(models.TextChoices):
    NEW = "new", _("New")
    IN_PROGRESS = "in_progress", _("In progress")
    DONE = "done", _("Completed")
    REJECTED = "rejected", _("Rejected")


CLOSED_STATUSES = frozenset({TicketStatus.DONE, TicketStatus.REJECTED})
ALLOWED_STATUS_TRANSITION = {
    TicketStatus.NEW: frozenset({TicketStatus.IN_PROGRESS, TicketStatus.REJECTED}),
    TicketStatus.IN_PROGRESS: CLOSED_STATUSES,
    TicketStatus.DONE: frozenset(),
    TicketStatus.REJECTED: frozenset(),
}
