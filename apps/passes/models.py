from __future__ import annotations

from typing import TYPE_CHECKING

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import TimeStampedModel
from apps.passes.constants import (
    ACTIVE_PASS_STATUSES,
    CHOICE_MAX_LENGTH,
    DAY_PASS_END,
    DAY_PASS_START,
    DOCUMENT_NUMBER_MAX_LENGTH,
    GUEST_NAME_MAX_LENGTH,
    MAX_FUTURE_PASSES,
    TIME_DISPLAY_FORMAT,
    PassStatus,
    PassType,
)
from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency
from apps.users.models import User

if TYPE_CHECKING:
    from apps.housing.models import Building


ErrorMap = dict[str, list[ValidationError]]


class GuestPass(TimeStampedModel):
    residency = models.ForeignKey(
        Residency,
        on_delete=models.CASCADE,
        related_name="guest_passes",
        verbose_name=_("residency"),
    )

    guest_name = models.CharField(
        _("guest full name"),
        max_length=GUEST_NAME_MAX_LENGTH,
        help_text=_("As written in the guest's document."),
    )

    document_number = models.CharField(
        _("document number"),
        max_length=DOCUMENT_NUMBER_MAX_LENGTH,
        help_text=_("ID card or passport number of the guest."),
    )

    pass_type = models.CharField(
        _("pass type"),
        max_length=CHOICE_MAX_LENGTH,
        choices=PassType.choices,
        default=PassType.DAY,
    )

    visit_date = models.DateField(
        _("visit date"),
        help_text=_("The day of the visit; it must be inside the residency."),
    )

    time_from = models.TimeField(
        _("time from"),
        null=True,
        blank=True,
        help_text=_("Only for a day pass: from 08:00."),
    )

    time_to = models.TimeField(
        _("time to"),
        null=True,
        blank=True,
        help_text=_("Only for a day pass: until 22:00."),
    )

    status = models.CharField(
        _("status"),
        max_length=CHOICE_MAX_LENGTH,
        choices=PassStatus.choices,
        default=PassStatus.PENDING,
        db_index=True,
    )

    student_comment = models.TextField(
        _("student comment"),
        blank=True,
    )

    rejection_reason = models.TextField(
        _("rejection reason"),
        blank=True,
    )

    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_passes",
        verbose_name=_("reviewed by"),
    )

    class Meta:
        verbose_name = _("guest pass")
        verbose_name_plural = _("guest passes")
        ordering = ["-visit_date", "-pk"]
        get_latest_by = "created_at"
        indexes = [
            models.Index(fields=["visit_date", "status"]),
            models.Index(fields=["residency", "status"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(time_from__isnull=True)
                    | Q(time_to__isnull=True)
                    | Q(time_from__lt=F("time_to"))
                ),
                name="passes_time_from_before_time_to",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.guest_name} — {self.get_pass_type_display()} ({self.visit_date})"

    def get_building(self) -> Building:
        """[Т2.4] The building of the pass: residency → bed → room → floor."""
        return self.residency.bed.room.floor.building

    def clean(self) -> None:
        super().clean()

        errors: ErrorMap = {}

        if self._state.adding:
            self._check_new_pass(errors)

        self._check_day_time(errors)

        if errors:
            raise ValidationError(errors)

    def _check_new_pass(self, errors: ErrorMap) -> None:
        """
        [Т2.1] Active residency, visit inside its dates, not in the past.
        [Т2.2] Not more than MAX_FUTURE_PASSES pending or approved future passes.
        """
        today = timezone.localdate()

        if self.visit_date and self.visit_date < today:
            _add(
                errors,
                "visit_date",
                _("The visit date cannot be in the past."),
            )

        if self.residency_id is None:
            return

        residency = self.residency

        if residency.status != ResidencyStatus.ACTIVE:
            _add(
                errors,
                NON_FIELD_ERRORS,
                _("A pass can be ordered only for an active residency."),
            )
            return

        if self.visit_date and not (
            residency.start_date <= self.visit_date <= residency.planned_end_date
        ):
            _add(
                errors,
                "visit_date",
                _("The visit date must be within the dates of your residency."),
            )

        future_passes = GuestPass.objects.filter(
            residency_id=self.residency_id,
            visit_date__gte=today,
            status__in=ACTIVE_PASS_STATUSES,
        ).count()

        if future_passes >= MAX_FUTURE_PASSES:
            _add(
                errors,
                NON_FIELD_ERRORS,
                ValidationError(
                    _(
                        "You cannot have more than %(limit)s pending or approved "
                        "passes for future dates."
                    ),
                    code="too_many_passes",
                    params={"limit": MAX_FUTURE_PASSES},
                ),
            )

    def _check_day_time(self, errors: ErrorMap) -> None:
        """[Т2.2] A day pass needs both times, 08:00–22:00, start before end."""
        if self.pass_type != PassType.DAY:
            return

        if self.time_from is None or self.time_to is None:
            _add(
                errors,
                "time_from",
                _("A day pass needs both the start and the end time."),
            )
            return

        if self.time_from < DAY_PASS_START or self.time_to > DAY_PASS_END:
            _add(
                errors,
                "time_from",
                ValidationError(
                    _("A day pass is allowed from %(start)s to %(end)s."),
                    code="outside_day_hours",
                    params={
                        "start": DAY_PASS_START.strftime(TIME_DISPLAY_FORMAT),
                        "end": DAY_PASS_END.strftime(TIME_DISPLAY_FORMAT),
                    },
                ),
            )

        if self.time_from >= self.time_to:
            _add(
                errors,
                "time_to",
                _("The end of the visit must be later than its start."),
            )


def _add(errors: ErrorMap, field: str, message: object) -> None:
    error = (
        message if isinstance(message, ValidationError) else ValidationError(message)
    )
    errors.setdefault(field, []).append(error)
