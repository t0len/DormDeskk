import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from celery import Task
from kombu.exceptions import OperationalError

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import F, Q, QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.housing.models import Building
from apps.passes.cache import invalidate_today_passes
from apps.passes.constants import (
    ACTIVE_PASS_STATUSES,
    NOTIFY_SECURITY_DAYS_AHEAD,
    REJECTABLE_STATUSES,
    PassStatus,
    PassType,
)
from apps.passes.models import GuestPass
from apps.passes.tasks import (
    notify_security_approved_pass,
    notify_student_pass_decision,
)
from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency
from apps.residency.services import active_residency_for
from apps.users.models import User
from apps.users.services import is_commandant, is_security, is_student

logger = logging.getLogger(__name__)

BUILDING_PATH = "residency__bed__room__floor__building"
BUILDING_ID_PATH = f"{BUILDING_PATH}_id"
BUILDING_SECURITY_PATH = f"{BUILDING_PATH}__security"


def passes_visible_to(user: User) -> QuerySet[GuestPass]:
    passes = GuestPass.objects.select_related(
        "residency__student",
        "residency__bed__room__floor__building",
        "reviewed_by",
    )

    if is_student(user):
        return passes.filter(residency__student=user)

    if is_commandant(user):
        return passes.filter(residency__bed__room__floor__building__commandant=user)

    if is_security(user):
        return passes.filter(
            residency__bed__room__floor__building__security=user,
            status=PassStatus.APPROVED,
        )

    return passes.none()


def with_list_fields(passes: QuerySet[GuestPass]) -> QuerySet[GuestPass]:
    return passes.select_related(None).annotate(
        student_email=F("residency__student__email"),
        building_name=F(f"{BUILDING_PATH}__name"),
        room_number=F("residency__bed__room__number"),
    )


def with_detail_fields(passes: QuerySet[GuestPass]) -> QuerySet[GuestPass]:
    return passes.prefetch_related(BUILDING_SECURITY_PATH)


def create_pass(*, student: User, data: dict[str, Any]) -> GuestPass:
    residency = active_residency_for(student)

    if residency is None:
        raise ValidationError(
            _("You have no active residency, so you cannot order a pass.")
        )

    with transaction.atomic():
        Residency.objects.select_for_update().get(pk=residency.pk)

        guest_pass = GuestPass(residency=residency, **data)
        guest_pass.full_clean()
        guest_pass.save()

    return guest_pass


def update_comment(*, guest_pass: GuestPass, comment: str) -> GuestPass:
    return _change_status(
        guest_pass,
        allowed=frozenset({PassStatus.PENDING}),
        changes={"student_comment": comment},
        error=_("You can change the comment only while the pass is pending."),
    )


def cancel_pass(*, student: User, guest_pass: GuestPass) -> GuestPass:
    if guest_pass.residency.student_id != student.pk:
        raise PermissionDenied(
            _("Only the student who ordered the pass can cancel it.")
        )

    return _change_status(
        guest_pass,
        allowed=frozenset({PassStatus.PENDING}),
        changes={"status": PassStatus.CANCELLED},
        error=_("Only a pending pass can be cancelled."),
    )


def _change_status(
    guest_pass: GuestPass,
    *,
    allowed: frozenset[str],
    changes: dict[str, Any],
    error: str,
) -> GuestPass:
    updated = GuestPass.objects.filter(
        pk=guest_pass.pk,
        status__in=allowed,
    ).update(
        **changes,
        updated_at=timezone.now(),
    )

    if not updated:
        raise ValidationError(error)

    guest_pass.refresh_from_db(fields=[*changes, "updated_at"])
    return guest_pass


def approve_pass(*, reviewer: User, guest_pass: GuestPass) -> GuestPass:
    _ensure_reviewer(reviewer, guest_pass)

    today = timezone.localdate()

    if guest_pass.visit_date < today:
        raise ValidationError(_("The visit date has already passed."))

    if guest_pass.residency.status != ResidencyStatus.ACTIVE:
        raise ValidationError(_("The student no longer lives in the dormitory."))

    guest_pass = _change_status(
        guest_pass,
        allowed=frozenset({PassStatus.PENDING}),
        changes={
            "status": PassStatus.APPROVED,
            "reviewed_by": reviewer,
            "rejection_reason": "",
        },
        error=_("Only a pending pass can be approved."),
    )

    building_id = guest_pass.get_building().pk

    _after_commit(lambda: invalidate_today_passes(building_id))
    _queue_after_commit(notify_student_pass_decision, guest_pass.pk)

    if guest_pass.visit_date <= today + timedelta(days=NOTIFY_SECURITY_DAYS_AHEAD):
        _queue_after_commit(notify_security_approved_pass, guest_pass.pk)

    return guest_pass


def reject_pass(
    *,
    reviewer: User,
    guest_pass: GuestPass,
    reason: str,
) -> GuestPass:
    _ensure_reviewer(reviewer, guest_pass)

    reason = reason.strip()

    if not reason:
        raise ValidationError(
            {"rejection_reason": _("Give the reason of the rejection.")}
        )

    guest_pass = _change_status(
        guest_pass,
        allowed=REJECTABLE_STATUSES,
        changes={
            "status": PassStatus.REJECTED,
            "reviewed_by": reviewer,
            "rejection_reason": reason,
        },
        error=_("Only a pending or approved pass can be rejected."),
    )

    building_id = guest_pass.get_building().pk

    _after_commit(lambda: invalidate_today_passes(building_id))
    _queue_after_commit(notify_student_pass_decision, guest_pass.pk)

    return guest_pass


def expire_overdue(
    *,
    now: datetime | None = None,
    queryset: QuerySet[GuestPass] | None = None,
) -> int:
    local_now = timezone.localtime(now)
    today = local_now.date()

    passes = GuestPass.objects.all()

    if queryset is not None:
        passes = passes.filter(pk__in=queryset.values("pk"))

    overdue = passes.filter(status__in=ACTIVE_PASS_STATUSES).filter(
        Q(visit_date__lt=today)
        | Q(
            visit_date=today,
            pass_type=PassType.DAY,
            time_to__lte=local_now.time(),
        )
    )

    building_ids = set(overdue.values_list(BUILDING_ID_PATH, flat=True))

    expired = overdue.update(
        status=PassStatus.EXPIRED,
        updated_at=timezone.now(),
    )

    for building_id in building_ids:
        invalidate_today_passes(building_id)

    return expired


def secured_buildings(guard: User) -> QuerySet[Building]:
    return Building.objects.filter(
        security=guard,
        is_active=True,
    ).order_by("name")


def today_pass_rows(building_id: int) -> list[dict[str, Any]]:
    rows = (
        GuestPass.objects.filter(
            status=PassStatus.APPROVED,
            visit_date=timezone.localdate(),
            residency__bed__room__floor__building_id=building_id,
        )
        .annotate(
            building_id=F("residency__bed__room__floor__building_id"),
            building_name=F("residency__bed__room__floor__building__name"),
            room_number=F("residency__bed__room__number"),
            student_email=F("residency__student__email"),
        )
        .order_by("time_from", "guest_name")
        .values(
            "id",
            "guest_name",
            "document_number",
            "pass_type",
            "time_from",
            "time_to",
            "building_id",
            "building_name",
            "room_number",
            "student_email",
        )
    )

    return list(rows)


def _ensure_reviewer(reviewer: User, guest_pass: GuestPass) -> None:
    if reviewer.is_superuser:
        return

    if not (
        is_commandant(reviewer)
        and guest_pass.get_building().commandant_id == reviewer.pk
    ):
        raise PermissionDenied(
            _("Only the commandant of this building can review the pass.")
        )


def _after_commit(callback: Callable[[], None]) -> None:
    transaction.on_commit(callback, robust=True)


def _queue_after_commit(task: Task, *args: object) -> None:
    def send() -> None:
        try:
            task.delay(*args)
        except (OSError, OperationalError):
            logger.exception("Could not queue %s", task.name)

    _after_commit(send)
