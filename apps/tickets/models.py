from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MaxLengthValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import TimeStampedModel
from apps.residency.constants import ResidencyStatus
from apps.tickets.constants import (
    ALLOWED_STATUS_TRANSITION,
    CLOSED_STATUSES,
    CONSTANTS_MAXIMUM_LENGTH,
    TICKET_COMMENT_MAXIMUM_LENGTH,
    TITLE_MAXIMUM_LENGTH,
    TicketCategory,
    TicketPriority,
    TicketStatus,
)
from apps.users.services import is_commandant, is_student


class Ticket(TimeStampedModel):
    residency = models.ForeignKey(
        "residency.Residency",
        on_delete=models.PROTECT,
        related_name="tickets",
        verbose_name=_("residency"),
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="tickets",
        verbose_name=_("author"),
    )
    category = models.CharField(
        _("category"),
        max_length=CONSTANTS_MAXIMUM_LENGTH,
        choices=TicketCategory.choices,
    )
    title = models.CharField(_("title"), max_length=TITLE_MAXIMUM_LENGTH)
    description = models.TextField(_("description"))
    photo = models.ImageField(_("photo"), upload_to="tickets/%Y/%m", blank=True)
    priority = models.CharField(
        _("priority"),
        max_length=CONSTANTS_MAXIMUM_LENGTH,
        choices=TicketPriority.choices,
        default=TicketPriority.MEDIUM,
    )
    status = models.CharField(
        _("status"),
        max_length=CONSTANTS_MAXIMUM_LENGTH,
        choices=TicketStatus.choices,
        default=TicketStatus.NEW,
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="assigned_tickets",
        verbose_name=_("assignee"),
        blank=True,
        null=True,
    )
    closed_at = models.DateTimeField(_("closure date"), blank=True, null=True)
    escalated_at = models.DateTimeField(_("escalation time"), null=True, blank=True)

    class Meta:
        verbose_name = _("repair ticket")
        verbose_name_plural = _("repair tickets")
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        super().clean()
        errors = {}
        self.title = self.title.strip()
        self.description = self.description.strip()
        if not self.title:
            errors["title"] = gettext("Enter a title.")
        if not self.description:
            errors["description"] = gettext("Enter a description.")
        previous = type(self).objects.filter(pk=self.pk).first() if self.pk else None
        try:
            if self.author_id and not is_student(self.author):
                errors["author"] = gettext("Only a student can be the ticket author.")
            if self.residency_id:
                residency = self.residency
                if self.author_id and residency.student_id != self.author_id:
                    errors["residency"] = gettext(
                        "The residency must belong to the ticket author."
                    )
                # Existing repairs can still be processed after the student leaves.
                if previous is None:
                    today = timezone.localdate()
                    end_date = residency.actual_end_date or residency.planned_end_date
                    if (
                        residency.status != ResidencyStatus.ACTIVE
                        or not residency.start_date <= today <= end_date
                    ):
                        errors["residency"] = gettext(
                            "An active residency is required."
                        )
        except ObjectDoesNotExist:
            errors["__all__"] = gettext(
                "The selected author or residency does not exist."
            )
        if previous is None:
            if self.status != TicketStatus.NEW:
                errors["status"] = gettext("A new ticket must have status New.")
        else:
            if (self.author_id, self.residency_id) != (
                previous.author_id,
                previous.residency_id,
            ):
                errors["__all__"] = gettext(
                    "The author and residency cannot be changed."
                )
            if self.status != previous.status and self.status not in (
                ALLOWED_STATUS_TRANSITION.get(previous.status, frozenset())
            ):
                errors["status"] = gettext("This status transition is not allowed.")
        if self.status in CLOSED_STATUSES and self.closed_at is None:
            errors["closed_at"] = gettext("A closed ticket must have a closure date.")
        elif self.status not in CLOSED_STATUSES and self.closed_at is not None:
            errors["closed_at"] = gettext("An open ticket cannot have a closure date.")
        if errors:
            raise ValidationError(errors)

    def save(self, *args: object, **kwargs: object) -> None:
        self.full_clean()
        super().save(*args, **kwargs)


class TicketComment(TimeStampedModel):
    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="comments",
        verbose_name=_("ticket"),
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ticket_comments",
        verbose_name=_("author"),
    )
    text = models.TextField(
        _("text"),
        max_length=TICKET_COMMENT_MAXIMUM_LENGTH,
        validators=[MaxLengthValidator(TICKET_COMMENT_MAXIMUM_LENGTH)],
    )

    class Meta:
        verbose_name = _("ticket comment")
        verbose_name_plural = _("ticket comments")
        ordering = ["created_at", "pk"]

    def __str__(self) -> str:
        return gettext("Comment on ticket #%(id)s: %(text)s") % {
            "id": self.ticket_id,
            "text": self.text[:50],
        }

    def clean(self) -> None:
        super().clean()
        self.text = self.text.strip()
        if not self.text:
            raise ValidationError({"text": gettext("A comment cannot be empty.")})
        try:
            if self.author_id:
                if is_student(self.author):
                    if self.ticket_id and self.ticket.author_id != self.author_id:
                        raise ValidationError(
                            gettext("You cannot comment on another student's ticket.")
                        )
                    if self.ticket_id and self.ticket.status in CLOSED_STATUSES:
                        raise ValidationError(
                            gettext("You cannot comment on a closed ticket.")
                        )
                elif not is_commandant(self.author):
                    raise ValidationError(
                        gettext("Only students and commandants can comment.")
                    )
        except ObjectDoesNotExist as exc:
            raise ValidationError(
                gettext("The author or ticket does not exist.")
            ) from exc

    def save(self, *args: object, **kwargs: object) -> None:
        self.full_clean()
        super().save(*args, **kwargs)
