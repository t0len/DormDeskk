from datetime import timedelta
from functools import partial

from celery import shared_task

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import override

from apps.tickets.constants import TicketPriority, TicketStatus
from apps.tickets.models import Ticket


@shared_task
def notify_commandant_new_ticket(ticket_id: int, escalated: bool = False) -> None:
    ticket = (
        Ticket.objects.select_related(
            "residency__bed__room__floor__building__commandant",
        )
        .filter(pk=ticket_id)
        .first()
    )

    if ticket is None:
        return

    recipient = ticket.residency.bed.room.floor.building.commandant

    if recipient is None or not recipient.email or not recipient.is_active:
        return

    language = getattr(recipient, "preferred_language", None) or settings.LANGUAGE_CODE
    with override(language):
        subject = _("Ticket escalated") if escalated else _("New repair ticket")
        message = _("Ticket #%(id)s: %(title)s") % {
            "id": ticket.pk,
            "title": ticket.title,
        }

        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [recipient.email],
        )


@shared_task
def notify_student_status_changed(ticket_id: int, new_status: str) -> None:
    ticket = Ticket.objects.select_related("author").filter(pk=ticket_id).first()

    if ticket is None or not ticket.author.email or not ticket.author.is_active:
        return

    recipient = ticket.author

    language = getattr(recipient, "preferred_language", None) or settings.LANGUAGE_CODE
    with override(language):
        message = _("Ticket #%(id)s changed to %(status)s.") % {
            "id": ticket.pk,
            "status": TicketStatus(new_status).label,
        }

        send_mail(
            _("Repair ticket status changed"),
            message,
            settings.DEFAULT_FROM_EMAIL,
            [recipient.email],
        )


@shared_task
def escalate_stale_tickets() -> None:
    cutoff = timezone.now() - timedelta(hours=24)
    candidates = Ticket.objects.filter(
        status=TicketStatus.NEW,
        created_at__lt=cutoff,
        escalated_at__isnull=True,
    )

    ticket_ids = list(candidates.values_list("pk", flat=True))

    for ticket_id in ticket_ids:
        now = timezone.now()

        with transaction.atomic():
            updated = candidates.filter(pk=ticket_id).update(
                priority=TicketPriority.HIGH,
                escalated_at=now,
                updated_at=now,
            )

            if updated:
                transaction.on_commit(
                    partial(
                        notify_commandant_new_ticket.delay,
                        ticket_id,
                        escalated=True,
                    ),
                )
