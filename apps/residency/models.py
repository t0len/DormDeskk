from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.utils import timezone
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import TimeStampedModel
from apps.housing.constants import BedState
from apps.residency.constants import ApplicationStatus, ResidencyStatus, RoomTypeChoice

if TYPE_CHECKING:
    from apps.housing.models import Bed, Building
    from apps.users.models import User


class HousingApplication(TimeStampedModel):
    student: models.ForeignKey[User] = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="housing_applications",
        verbose_name=_("Student"),
    )
    preferred_building: models.ForeignKey[Building] = models.ForeignKey(
        "housing.Building",
        on_delete=models.PROTECT,
        related_name="applications",
        verbose_name=_("Preferred building"),
    )
    preferred_room_type: models.CharField = models.CharField(
        max_length=20,
        choices=RoomTypeChoice.choices,
        verbose_name=_("Preferred room type"),
    )
    comment: models.TextField = models.TextField(blank=True, verbose_name=_("Comment"))
    status: models.CharField = models.CharField(
        max_length=20,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.PENDING,
        verbose_name=_("Status"),
    )
    reviewed_by: models.ForeignKey[User | None] = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_applications",
        verbose_name=_("Reviewed by"),
    )
    reviewed_at: models.DateTimeField = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Review date"),
    )
    rejection_reason: models.TextField = models.TextField(
        blank=True,
        verbose_name=_("Rejection reason"),
    )

    class Meta:
        verbose_name = _("Housing application")
        verbose_name_plural = _("Housing applications")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Заявка #{self.id} - {self.student.email} ({self.get_status_display()})"

    def clean(self) -> None:
        super().clean()

        if self.student_id and self.status == ApplicationStatus.PENDING:
            existing_pending = HousingApplication.objects.filter(
                student_id=self.student_id,
                status=ApplicationStatus.PENDING,
            ).exclude(pk=self.pk)

            if existing_pending.exists():
                raise ValidationError(
                    _("You already have a pending housing application.")
                )

        if (
            self.status == ApplicationStatus.REJECTED
            and not self.rejection_reason.strip()
        ):
            raise ValidationError(
                {"rejection_reason": _("A rejection reason is required.")}
            )

    def save(self, *args, **kwargs: Any) -> None:
        self.full_clean()
        super().save(*args, **kwargs)


class Residency(TimeStampedModel):
    student: models.ForeignKey[User] = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="residencies",
        verbose_name=_("Student"),
    )
    bed: models.ForeignKey[Bed] = models.ForeignKey(
        "housing.Bed",
        on_delete=models.PROTECT,
        related_name="residencies",
        verbose_name=_("Bed"),
    )
    application: models.OneToOneField[HousingApplication | None] = models.OneToOneField(
        HousingApplication,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="residency",
        verbose_name=_("Application"),
    )
    start_date: models.DateField = models.DateField(verbose_name=_("Start date"))
    planned_end_date: models.DateField = models.DateField(
        verbose_name=_("Planned end date")
    )
    actual_end_date: models.DateField = models.DateField(
        null=True, blank=True, verbose_name=_("Actual end date")
    )
    status: models.CharField = models.CharField(
        max_length=20,
        choices=ResidencyStatus.choices,
        default=ResidencyStatus.ACTIVE,
        verbose_name=_("Residency status"),
    )

    class Meta:
        verbose_name = _("Residency")
        verbose_name_plural = _("Residencies")
        ordering = ["-start_date"]

    def __str__(self) -> str:
        return f"Заселение: {self.student.email} -> Место {self.bed}"

    def clean(self) -> None:
        super().clean()

        if (
            self.start_date
            and self.planned_end_date
            and self.planned_end_date <= self.start_date
        ):
            raise ValidationError(
                {
                    "planned_end_date": (
                        _("The planned end date must be after the start date.")
                    )
                }
            )

        if self.status == ResidencyStatus.ACTIVE:
            if self.student_id:
                active_residency = Residency.objects.filter(
                    student_id=self.student_id, 
                    status=ResidencyStatus.ACTIVE,
            ).exclude(pk=self.pk)
                
                if active_residency.exists():
                    raise ValidationError(
                         _("The student already has an active residency.")
                    )
            try:
                bed = self.bed if self.bed_id else None
            except ObjectDoesNotExist:
                bed = None

            if bed is not None and bed.state != BedState.NORMAL:
                raise ValidationError(
                    {"bed": _("The selected bed is unavailable.")}
                )

            if self.bed_id and self.start_date and self.planned_end_date:
                overlapping = Residency.objects.filter(
                    bed_id=self.bed_id,
                    status=ResidencyStatus.ACTIVE,
                    start_date__lte=self.planned_end_date,
                ).filter(
                    models.Q(actual_end_date__gte=self.start_date)
                    | models.Q(
                        actual_end_date__isnull=True,
                        planned_end_date__gte=self.start_date,
                    )
                ).exclude(pk=self.pk)

                if overlapping.exists():
                    raise ValidationError(
                        _("The bed has an overlapping active residency.")
                    )
        if self.status == ResidencyStatus.ENDED:
            if not self.actual_end_date:
                raise ValidationError(
                    {
                        "actual_end_date": _(
                            "The actual end date is required when moving out"
                        )
                    }
                )

            if self.start_date and self.actual_end_date < self.start_date:
                raise ValidationError(
                    {
                        "actual_end_date": _(
                            "The actual end date cannot be before the start date."
                        )
                    }
                )

            if self.actual_end_date > timezone.localdate():
                raise ValidationError(
                    {
                        "actual_end_date": _(
                            "The move out date cannot be in the future."
                        )
                    }
                )

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.full_clean()
        super().save(*args, **kwargs)


class ApplicationStatusLog(TimeStampedModel):
    application: models.ForeignKey[HousingApplication] = models.ForeignKey(
        HousingApplication,
        on_delete=models.CASCADE,
        related_name="status_logs",
        verbose_name=_("Application"),
    )
    old_status: models.CharField = models.CharField(
        max_length=20, choices=ApplicationStatus.choices, verbose_name=_("Old status")
    )
    new_status: models.CharField = models.CharField(
        max_length=20, choices=ApplicationStatus.choices, verbose_name=_("New status")
    )
    changed_by: models.ForeignKey[User] = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        verbose_name=_("Changed by"),
    )

    class Meta:
        verbose_name = _("Application status log")
        verbose_name_plural = _("Application status logs")

    def __str__(self) -> str:
        return f"Заявка #{self.application_id}: {self.old_status} -> {self.new_status}"
