from argparse import ArgumentParser

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.residency.models import Residency
from apps.tickets.constants import TicketCategory, TicketPriority
from apps.tickets.models import Ticket, TicketComment
from apps.tickets.services import residency_for_new_ticket
from apps.users.models import User

DEMO_STUDENT_EMAIL = "residency-demo-active@example.com"
DEMO_TICKETS = (
    (TicketCategory.PLUMBING, TicketPriority.HIGH, "Leaking tap"),
    (TicketCategory.ELECTRICITY, TicketPriority.MEDIUM, "Ceiling light is out"),
    (TicketCategory.FURNITURE, TicketPriority.LOW, "Loose desk handle"),
)


class Command(BaseCommand):
    help = "Create sample repair tickets and comments for an active resident."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--student-email", default=DEMO_STUDENT_EMAIL)

    @transaction.atomic
    def handle(self, *args: object, **options: str) -> None:
        student = User.objects.filter(
            email__iexact=options["student_email"],
            is_active=True,
            role=User.Role.STUDENT,
        ).first()
        if student is None:
            raise CommandError("Run seed_residency or provide an active student email.")

        residency = residency_for_new_ticket(student)
        if residency is None:
            raise CommandError("The student needs a current active residency.")

        # Serialize repeated seed commands for the same resident.
        Residency.objects.select_for_update().get(pk=residency.pk)

        created_tickets = 0
        created_comments = 0
        for category, priority, issue in DEMO_TICKETS:
            ticket, created = Ticket.objects.get_or_create(
                author=student,
                residency=residency,
                title=f"[Demo] {issue}",
                defaults={
                    "description": f"{issue}. Please inspect it during the next round.",
                    "category": category,
                    "priority": priority,
                },
            )
            created_tickets += int(created)

            if created:
                TicketComment.objects.create(
                    ticket=ticket,
                    author=student,
                    text="I can show the issue after 17:00.",
                )
                created_comments += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {created_tickets} tickets and {created_comments} comments."
            ),
        )
