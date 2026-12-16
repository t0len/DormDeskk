from collections import defaultdict
from datetime import timedelta

from celery import shared_task

from django.conf import settings
from django.core.mail import send_mail
from django.utils import formats, timezone, translation
from django.utils.translation import gettext as _

from apps.passes.constants import (
    NOTIFY_SECURITY_APPROVED_PASS_TASK,
    NOTIFY_SECURITY_DAYS_AHEAD,
    NOTIFY_STUDENT_PASS_DECISION_TASK,
    PassStatus,
)
from apps.passes.models import GuestPass
from apps.passes.schedule import EXPIRE_OVERDUE_PASSES_TASK
from apps.users.models import User

DATE_FORMAT = "DATE_FORMAT"
TIME_FORMAT = "TIME_FORMAT"
NO_TIME = "—"


@shared_task(name=NOTIFY_STUDENT_PASS_DECISION_TASK)
def notify_student_pass_decision(pass_id: int) -> bool:
    guest_pass = (
        GuestPass.objects.select_related("residency__student")
        .filter(
            pk=pass_id,
            status__in=[PassStatus.APPROVED, PassStatus.REJECTED],
        )
        .first()
    )

    if guest_pass is None:
        return False

    student = guest_pass.residency.student

    if not student.is_active:
        return False

    with translation.override(student.preferred_language):
        values = {
            "guest": guest_pass.guest_name,
            "date": formats.date_format(guest_pass.visit_date, DATE_FORMAT),
            "reason": guest_pass.rejection_reason,
        }

        if guest_pass.status == PassStatus.APPROVED:
            subject = _("Your guest pass is approved")
            message = _("The pass for %(guest)s on %(date)s is approved.") % values
        else:
            subject = _("Your guest pass is rejected")
            message = (
                _("The pass for %(guest)s on %(date)s is rejected. Reason: %(reason)s")
                % values
            )

        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [student.email],
        )

    return True


@shared_task(name=NOTIFY_SECURITY_APPROVED_PASS_TASK)
def notify_security_approved_pass(pass_id: int) -> int:
    guest_pass = (
        GuestPass.objects.select_related(
            "residency__student",
            "residency__bed__room__floor__building",
        )
        .filter(
            pk=pass_id,
            status=PassStatus.APPROVED,
        )
        .first()
    )

    if guest_pass is None:
        return 0

    today = timezone.localdate()

    if not (
        today
        <= guest_pass.visit_date
        <= today + timedelta(days=NOTIFY_SECURITY_DAYS_AHEAD)
    ):
        return 0

    building = guest_pass.get_building()

    guards = User.objects.filter(
        secured_building=building,
        role=User.Role.SECURITY,
        is_active=True,
    )

    recipients: dict[str, list[str]] = defaultdict(list)

    for guard in guards:
        recipients[guard.preferred_language].append(guard.email)

    for language, emails in recipients.items():
        with translation.override(language):
            values = {
                "guest": guest_pass.guest_name,
                "document": guest_pass.document_number,
                "date": formats.date_format(guest_pass.visit_date, DATE_FORMAT),
                "time_from": _time(guest_pass.time_from),
                "time_to": _time(guest_pass.time_to),
                "building": building.name,
                "room": guest_pass.residency.bed.room.number,
                "student": guest_pass.residency.student.email,
            }

            send_mail(
                _("Approved guest: %(guest)s") % values,
                _(
                    "Guest: %(guest)s, document %(document)s.\n"
                    "Visit: %(date)s, %(time_from)s-%(time_to)s.\n"
                    "Building %(building)s, room %(room)s, student %(student)s."
                )
                % values,
                settings.DEFAULT_FROM_EMAIL,
                emails,
            )

    return sum(len(emails) for emails in recipients.values())


@shared_task(name=EXPIRE_OVERDUE_PASSES_TASK)
def expire_overdue_passes() -> int:
    from apps.passes.services import expire_overdue

    return expire_overdue()


def _time(value: object) -> str:
    if value is None:
        return NO_TIME

    return formats.time_format(value, TIME_FORMAT)
