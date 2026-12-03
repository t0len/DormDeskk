from celery import shared_task

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from apps.residency.constants import ApplicationStatus, ResidencyStatus
from apps.residency.models import HousingApplication, Residency
from apps.users.models import User


@shared_task(name="apps.residency.tasks.notify_application_decision")
def notify_application_decision(application_id: int) -> bool:
    application = (
        HousingApplication.objects.select_related(
            "student",
            "preferred_building",
        )
        .filter(pk=application_id, student__is_active=True)
        .first()
    )

    if application is None:
        return False

    student = application.student

    with translation.override(student.preferred_language):
        if application.status == ApplicationStatus.APPROVED:
            subject = _("Housing application approved")
            message = _(
                "Your housing application for %(building)s has been approved."
            ) % {
                "building": application.preferred_building.name,
            }

        elif application.status == ApplicationStatus.REJECTED:
            subject = _("Housing application rejected")
            message = _(
                "Your housing application has been rejected. Reason: %(reason)s"
            ) % {
                "reason": application.rejection_reason,
            }

        else:
            return False

        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[student.email],
        )

    return True


@shared_task(name="apps.residency.tasks.notify_student_move_out")
def notify_student_move_out(residency_id: int) -> bool:
    residency = (
        Residency.objects.select_related("student")
        .filter(
            pk=residency_id,
            status=ResidencyStatus.ENDED,
            student__is_active=True,
        )
        .first()
    )

    if residency is None:
        return False

    student = residency.student

    with translation.override(student.preferred_language):
        send_mail(
            subject=_("Dormitory residency completed"),
            message=_("Your dormitory residency ended on %(date)s.")
            % {
                "date": residency.actual_end_date,
            },
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[student.email],
        )

    return True


@shared_task(name="apps.residency.tasks.flag_overdue_residencies")
def flag_overdue_residencies() -> int:
    today = timezone.localdate()

    overdue = Residency.objects.filter(
        status=ResidencyStatus.ACTIVE,
        planned_end_date__lt=today,
    ).select_related(
        "student",
        "bed",
        "bed__room",
        "bed__room__floor",
        "bed__room__floor__building",
        "bed__room__floor__building__commandant",
    )

    notified = 0

    for residency in overdue:
        building = residency.bed.room.floor.building
        commandant = building.commandant

        if (
            commandant is None
            or not commandant.is_active
            or commandant.role != User.Role.COMMANDANT
        ):
            continue

        with translation.override(commandant.preferred_language):
            send_mail(
                subject=_("Overdue dormitory residency"),
                message=_(
                    "Student %(student)s has an overdue "
                    "residency in %(building)s. "
                    "Planned end date: %(date)s."
                )
                % {
                    "student": residency.student.email,
                    "building": building.name,
                    "date": residency.planned_end_date,
                },
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[commandant.email],
            )

        notified += 1

    return notified
