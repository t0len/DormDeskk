from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.passes.constants import PassStatus
from apps.passes.models import GuestPass
from apps.residency.models import Residency
from apps.residency.services import active_residency_for
from apps.users.models import User
from apps.users.services import is_commandant, is_security, is_student

def passes_visible_to(user: User) -> QuerySet[GuestPass]:
    """Student: own passes. Commandant: own buildings. Guard: approved ones there."""
    passes = GuestPass.objects.select_related(
        "residency__student",
        "residency__bed__room__floor__building",
        "reviewed_by",
    )

    if is_student(user):
        return passes.filter(residency__student=user)

    if is_commandant(user):
        return passes.filter(
            residency__bed__room__floor__building__commandant=user
        )

    if is_security(user):
        return passes.filter(
            residency__bed__room__floor__building__security=user,
            status=PassStatus.APPROVED,
        )

    return passes.none()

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
