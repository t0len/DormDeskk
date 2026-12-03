from django.db import models
from django.utils.translation import gettext_lazy as _


class ApplicationStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    APPROVED = "approved", _("Approved")
    REJECTED = "rejected", _("Rejected")
    CANCELLED = "cancelled", _("Cancelled by student")


class ResidencyStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    ENDED = "ended", _("Ended")


class RoomTypeChoice(models.TextChoices):
    DOUBLE = "double", _("Double room")
    TRIPLE = "triple", _("Triple room")
    QUAD = "quad", _("Quad room")


# constants - to check
