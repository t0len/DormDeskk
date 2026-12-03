import logging
from collections import defaultdict
from datetime import timedelta

from celery import shared_task
from kombu.exceptions import OperationalError

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from apps.users.constants import(
    PROFILE_REMINDER_AFTER_DAYS,
    REMIND_STUDENTS_TASK,
    SEND_OTP_EMAIL_TASK,
    SEND_PASSWORD_CHANGED_EMAIL_TASK,
)
from apps.users.models import User
from apps.users.redis_access import mark_profile_reminder_sent

logger = logging.getLogger(__name__)


def queue_password_changed_email(user_id: int) -> None:

    try:
        send_password_changed_email.delay(user_id)
    except(OSError, OperationalError):
        logger.exception("Could not queue the password")


@shared_task(name=SEND_OTP_EMAIL_TASK)
def send_otp_email(user_id: int, code: str) -> bool:

    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        return False
    with translation.override(user.preferred_language):
        send_mail(
            subject=_("Your dormdesk code"),
            message=_("Your one-time code is %(code)s") % {"code": code},
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
        )
    return True

@shared_task(name=SEND_PASSWORD_CHANGED_EMAIL_TASK)
def send_password_changed_email(user_id: int) -> bool:

    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        return False
    with translation.override(user.preferred_language):
        send_mail(
            subject=_("your dormdesk password was changed"),
            message=_("the password for %(email)s was changed")
            % {"email": user.email},
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
        )
    return True

@shared_task(name=REMIND_STUDENTS_TASK)
def remind_students_without_profile() -> int:

    threshold = timezone.now() - timedelta(days=PROFILE_REMINDER_AFTER_DAYS)
    students = list(
        User.objects.filter(
            role=User.Role.STUDENT,
            is_active = True,
            created_at__lte=threshold,
            student_profile__isnull=True,
        ).order_by("email")
    )
    grouped: dict[str, list[str]] = defaultdict(list)
    commandants = User.objects.filter(role=User.Role.COMMANDANT, is_active=True)
    for commandant in commandants:
        grouped[commandant.preferred_language].append(commandant.email)
    if not students or not grouped:
        return 0
    pending = [
        student for student in students if mark_profile_reminder_sent(student.pk)
    ]
    if not pending:
        return 0
    student_lines = "\n".join(student.email for student in pending)
    for language, recipients in grouped.items():
        with translation.override(language):
            send_mail(
                subject=_("Students without a profile"),
                message=_("These students have no profile: \n%(students)s")
                %{"students": student_lines},
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=recipients,
            )
    return len(pending)