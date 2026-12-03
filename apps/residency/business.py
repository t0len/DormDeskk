from functools import partial

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.housing.constants import BedState
from apps.housing.models import Bed
from apps.housing.tasks import rebuild_building_occupancy
from apps.residency.constants import ApplicationStatus, ResidencyStatus
from apps.residency.models import (
    ApplicationStatusLog,
    HousingApplication,
    Residency,
)
from apps.residency.tasks import (
    notify_application_decision,
    notify_student_move_out,
)
from apps.users.models import User


def require_pending(application):
    if application.status != ApplicationStatus.PENDING:
        raise ValidationError(_("Only pending applications can be processed."))


def require_owner(application, actor):
    if (
        not actor.is_active
        or actor.role != User.Role.STUDENT
        or application.student_id != actor.pk
    ):
        raise ValidationError(_("Access denied."))


def require_commandant(building, actor):
    if (
        not actor.is_active
        or actor.role != User.Role.COMMANDANT
        or building.commandant_id != actor.pk
    ):
        raise ValidationError(_("Access denied."))


def record_status_change(application, old_status, actor):
    return ApplicationStatusLog.objects.create(
        application=application,
        old_status=old_status,
        new_status=application.status,
        changed_by=actor,
    )


@transaction.atomic
def cancel_application(application, actor):
    application = HousingApplication.objects.select_for_update().get(pk=application.pk)

    require_owner(application, actor)
    require_pending(application)

    old_status = application.status
    application.status = ApplicationStatus.CANCELLED
    application.save()

    record_status_change(application, old_status, actor)

    return application


@transaction.atomic
def approve_application(application, actor):
    application = HousingApplication.objects.select_for_update().get(pk=application.pk)

    require_commandant(application.preferred_building, actor)
    require_pending(application)

    old_status = application.status

    application.status = ApplicationStatus.APPROVED
    application.reviewed_by = actor
    application.reviewed_at = timezone.now()
    application.rejection_reason = ""
    application.save()

    record_status_change(application, old_status, actor)

    transaction.on_commit(
        partial(
            notify_application_decision.delay,
            application.pk,
        ),
        robust=True,
    )

    return application


@transaction.atomic
def reject_application(application, actor, reason):
    application = HousingApplication.objects.select_for_update().get(pk=application.pk)

    require_commandant(application.preferred_building, actor)
    require_pending(application)

    reason = reason.strip()

    if not reason:
        raise ValidationError(
            {"rejection_reason": _("A rejection reason is required.")}
        )

    old_status = application.status

    application.status = ApplicationStatus.REJECTED
    application.reviewed_by = actor
    application.reviewed_at = timezone.now()
    application.rejection_reason = reason
    application.save()

    record_status_change(application, old_status, actor)

    transaction.on_commit(
        partial(
            notify_application_decision.delay,
            application.pk,
        ),
        robust=True,
    )

    return application


@transaction.atomic
def assign_bed(
    application,
    actor,
    bed_id,
    start_date,
    planned_end_date,
):
    application = HousingApplication.objects.select_for_update().get(pk=application.pk)

    require_commandant(application.preferred_building, actor)

    if application.status != ApplicationStatus.APPROVED:
        raise ValidationError(_("Only approved applications can receive a bed."))

    User.objects.select_for_update().get(pk=application.student_id)

    if Residency.objects.filter(application=application).exists():
        raise ValidationError(_("This application already has a residency."))

    if Residency.objects.filter(
        student=application.student,
        status=ResidencyStatus.ACTIVE,
    ).exists():
        raise ValidationError(_("The student already has an active residency."))

    try:
        bed = Bed.objects.select_for_update().get(pk=bed_id)
    except Bed.DoesNotExist as exc:
        raise ValidationError({"bed": _("The selected bed does not exist.")}) from exc

    building = bed.room.floor.building

    require_commandant(building, actor)

    if building.pk != application.preferred_building_id:
        raise ValidationError(
            {"bed": _("The bed must belong to the requested building.")}
        )

    if not building.is_active:
        raise ValidationError({"bed": _("The building is not active.")})

    if bed.state != BedState.NORMAL:
        raise ValidationError({"bed": _("The selected bed is unavailable.")})

    if bed.room.room_type != application.preferred_room_type:
        raise ValidationError(
            {"bed": _("The room type does not match the application.")}
        )

    if planned_end_date <= start_date:
        raise ValidationError({"planned_end_date": _("Invalid residency date range.")})

    if Residency.objects.filter(
        bed=bed,
        status=ResidencyStatus.ACTIVE,
    ).exists():
        raise ValidationError(
            {"bed": _("The selected bed already has an active residency.")}
        )

    residency = Residency(
        student=application.student,
        application=application,
        bed=bed,
        start_date=start_date,
        planned_end_date=planned_end_date,
        status=ResidencyStatus.ACTIVE,
    )

    residency.full_clean()
    residency.save()

    transaction.on_commit(
        partial(
            rebuild_building_occupancy.delay,
            building.pk,
            ),
        robust=True,
    )

    return residency


@transaction.atomic
def move_out(residency, actor, actual_end_date):
    residency = Residency.objects.select_for_update().get(pk=residency.pk)
    building_id = residency.bed.room.floor.building_id

    require_commandant(
        residency.bed.room.floor.building,
        actor,
    )

    if residency.status != ResidencyStatus.ACTIVE:
        raise ValidationError(_("Only active residencies can be ended."))

    if actual_end_date < residency.start_date:
        raise ValidationError(
            {
                "actual_end_date": _(
                    "The actual end date cannot be before the start date."
                )
            }
        )

    if actual_end_date > timezone.localdate():
        raise ValidationError(
            {"actual_end_date": _("The move-out date cannot be in the future.")}
        )

    residency.status = ResidencyStatus.ENDED
    residency.actual_end_date = actual_end_date
    residency.full_clean()
    residency.save()

    transaction.on_commit(
        partial(
            rebuild_building_occupancy.delay,
            building_id,
        ),
        robust=True,
    )

    transaction.on_commit(
        partial(
            notify_student_move_out.delay,
            residency.pk,
        ),
        robust=True,
    )

    return residency
