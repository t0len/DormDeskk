from functools import partial
from typing import TypedDict

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Count, IntegerField, OuterRef, QuerySet, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.residency.models import Residency
from apps.residency.services import active_residency_for
from apps.tickets.constants import (
    ALLOWED_STATUS_TRANSITION,
    CLOSED_STATUSES,
    TicketPriority,
)
from apps.tickets.models import Ticket, TicketComment
from apps.tickets.tasks import (
    notify_commandant_new_ticket,
    notify_student_status_changed,
)
from apps.users.models import User
from apps.users.services import is_commandant, is_student


class TicketContentChanges(TypedDict, total=False):
    description: str
    photo: str | UploadedFile


def residency_for_new_ticket(user: User) -> Residency | None:
    residency = active_residency_for(user)
    if residency is None:
        return None
    today = timezone.localdate()
    end_date = residency.actual_end_date or residency.planned_end_date
    if not residency.start_date <= today <= end_date:
        return None
    return residency


def create_ticket(
    *,
    actor: User,
    category: str,
    title: str,
    description: str,
    photo: UploadedFile | None = None,
    priority: str = TicketPriority.MEDIUM,
) -> Ticket:
    if not is_student(actor):
        raise PermissionDenied(_("Only a student can create a ticket."))
    residency = residency_for_new_ticket(actor)
    if residency is None:
        raise ValidationError(_("An active residency is required."))
    ticket = Ticket.objects.create(
        author=actor,
        residency=residency,
        category=category,
        title=title,
        description=description,
        photo=photo or "",
        priority=priority,
    )

    transaction.on_commit(partial(notify_commandant_new_ticket.delay, ticket.pk))
    return ticket


@transaction.atomic
def add_ticket_comment(*, ticket_id: int, actor: User, text: str) -> TicketComment:
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id)
    if is_student(actor):
        if ticket.author_id != actor.pk or ticket.status in CLOSED_STATUSES:
            raise PermissionDenied(_("You cannot comment on this ticket."))
    elif not commandant_manages_ticket(actor, ticket):
        raise PermissionDenied(_("You cannot comment on this ticket."))
    return TicketComment.objects.create(ticket=ticket, author=actor, text=text)


@transaction.atomic
def change_ticket_status(
    *,
    ticket_id: int,
    actor: User,
    new_status: str,
    comment: str = "",
) -> Ticket:
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id)

    if not commandant_manages_ticket(actor, ticket):
        raise PermissionDenied(
            _("Only the building commandant can change this ticket.")
        )

    if new_status not in ALLOWED_STATUS_TRANSITION.get(ticket.status, ()):
        raise ValidationError(_("This status transition is not allowed."))

    comment = comment.strip()

    if new_status in CLOSED_STATUSES and not comment:
        raise ValidationError(_("A comment is required to close or reject a ticket."))

    ticket.status = new_status
    ticket.closed_at = timezone.now() if new_status in CLOSED_STATUSES else None

    ticket.save(update_fields=["status", "closed_at", "updated_at"])

    if comment:
        TicketComment.objects.create(ticket=ticket, author=actor, text=comment)

    transaction.on_commit(
        partial(
            notify_student_status_changed.delay,
            ticket.pk,
            new_status,
        ),
    )

    return ticket


@transaction.atomic
def assign_ticket(*, ticket_id: int, actor: User, assigned_to: User | None) -> Ticket:
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id)

    if not commandant_manages_ticket(actor, ticket):
        raise PermissionDenied(
            _("Only the building commandant can assign this ticket.")
        )

    if assigned_to is not None and not assigned_to.is_active:
        raise ValidationError({"assigned_to": _("Select an active user.")})

    ticket.assigned_to = assigned_to
    ticket.save(update_fields=["assigned_to", "updated_at"])
    return ticket


def get_tickets_for_student(student_id: int) -> QuerySet[Ticket]:
    return Ticket.objects.filter(author_id=student_id).select_related(
        "residency__bed__room__floor__building",
        "assigned_to",
    )


def tickets_visible_to(actor: User | AnonymousUser) -> QuerySet[Ticket]:
    tickets = Ticket.objects.select_related(
        "author",
        "assigned_to",
        "residency__bed__room__floor__building",
    )

    if is_student(actor):
        return tickets.filter(author_id=actor.pk)

    if is_commandant(actor):
        return tickets.filter(
            residency__bed__room__floor__building__commandant_id=actor.pk,
        )

    return tickets.none()


def with_comment_counts(tickets: QuerySet[Ticket]) -> QuerySet[Ticket]:
    comment_counts = (
        TicketComment.objects.filter(ticket_id=OuterRef("pk"))
        .order_by()
        .values("ticket_id")
        .annotate(total=Count("pk"))
        .values("total")
    )
    return tickets.select_related(None).annotate(
        comments_count=Coalesce(
            Subquery(comment_counts, output_field=IntegerField()),
            0,
        ),
    )


def commandant_manages_ticket(
    actor: User | AnonymousUser,
    ticket: Ticket,
) -> bool:
    return (
        is_commandant(actor)
        and ticket.residency.bed.room.floor.building.commandant_id == actor.pk
    )


@transaction.atomic
def update_ticket_content(
    *,
    ticket_id: int,
    actor: User,
    changes: TicketContentChanges,
) -> Ticket:
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id)

    if not is_student(actor) or ticket.author_id != actor.pk:
        raise PermissionDenied(_("You can edit only your own tickets."))

    if ticket.status in CLOSED_STATUSES:
        raise PermissionDenied(_("Closed tickets cannot be edited."))

    if "description" in changes:
        ticket.description = changes["description"]

    if "photo" in changes:
        ticket.photo = changes["photo"]

    ticket.save(update_fields=["description", "photo", "updated_at"])
    return ticket


def _lock_own_open_comment(
    *,
    ticket_id: int,
    comment_id: int,
    actor: User,
) -> TicketComment:
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id)
    comment = TicketComment.objects.select_for_update().get(
        pk=comment_id,
        ticket_id=ticket.pk,
    )

    if comment.author_id != actor.pk or ticket.status in CLOSED_STATUSES:
        raise PermissionDenied(_("You cannot modify this comment."))

    participant = (
        is_student(actor) and ticket.author_id == actor.pk
    ) or commandant_manages_ticket(actor, ticket)

    if not participant:
        raise PermissionDenied(_("You cannot modify this comment."))

    return comment


@transaction.atomic
def update_ticket_comment(
    *,
    ticket_id: int,
    comment_id: int,
    actor: User,
    text: str,
) -> TicketComment:
    comment = _lock_own_open_comment(
        ticket_id=ticket_id,
        comment_id=comment_id,
        actor=actor,
    )

    comment.text = text

    comment.save(update_fields=["text", "updated_at"])
    return comment


@transaction.atomic
def delete_ticket_comment(
    *,
    ticket_id: int,
    comment_id: int,
    actor: User,
) -> None:
    comment = _lock_own_open_comment(
        ticket_id=ticket_id,
        comment_id=comment_id,
        actor=actor,
    )

    comment.delete()
