from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from rest_framework import status
from rest_framework.test import APITestCase

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override

from apps.housing.constants import RoomGender
from apps.housing.models import Bed, Building, Floor, Room
from apps.residency.models import Residency
from apps.tickets.constants import TicketPriority, TicketStatus
from apps.tickets.models import Ticket, TicketComment
from apps.tickets.tasks import escalate_stale_tickets


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "dormdesk-tickets-tests",
        },
    },
)
class TicketAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        user_model = get_user_model()
        cls.student = user_model.objects.create_user(email="student@example.test")
        cls.other = user_model.objects.create_user(email="other@example.test")
        cls.commandant = user_model.objects.create_user(
            email="commandant@example.com",
            role="commandant",
        )
        cls.other_commandant = user_model.objects.create_user(
            email="other-commandant@example.com",
            role="commandant",
        )

        residents = (
            (cls.student, cls.commandant),
            (cls.other, cls.other_commandant),
        )
        today = timezone.localdate()
        for index, (student, commandant) in enumerate(residents, start=1):
            building = Building.objects.create(
                name=f"Building {index}",
                address=f"Address {index}",
                commandant=commandant,
            )
            floor = Floor.objects.create(building=building, number=1)
            room = Room.objects.create(
                floor=floor,
                number="101",
                gender=RoomGender.MALE,
            )
            bed = Bed.objects.create(room=room, number=1)
            residency = Residency.objects.create(
                student=student,
                bed=bed,
                start_date=today - timedelta(days=1),
                planned_end_date=today + timedelta(days=10),
            )

            Ticket.objects.create(
                author=student,
                residency=residency,
                title="Repair request",
                description="The tap is leaking",
                category="plumbing",
            )

        cls.ticket = Ticket.objects.get(author=cls.student)

    def test_student_cannot_see_another_student_ticket(self) -> None:
        self.client.force_authenticate(user=self.other)
        response = self.client.get(reverse("tickets_api:list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = (
            response.data["results"]
            if isinstance(response.data, dict)
            else response.data
        )

        self.assertNotIn(self.ticket.pk, [row["id"] for row in results])
        detail = reverse("tickets_api:detail", kwargs={"ticket_id": self.ticket.pk})
        self.assertEqual(self.client.get(detail).status_code, status.HTTP_404_NOT_FOUND)

    def test_commandant_cannot_see_another_building_ticket(self) -> None:
        self.client.force_authenticate(user=self.other_commandant)
        url = reverse("tickets_api:detail", kwargs={"ticket_id": self.ticket.pk})
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_new_ticket_cannot_be_completed_directly(self) -> None:
        self.client.force_authenticate(user=self.commandant)
        url = reverse("tickets_api:change-status", kwargs={"ticket_id": self.ticket.pk})
        response = self.client.post(
            url,
            {
                "status": TicketStatus.DONE,
                "comment": "Fixed",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, TicketStatus.NEW)
        self.assertIsNone(self.ticket.closed_at)
        self.assertFalse(self.ticket.comments.exists())

    def test_comment_author_cannot_edit_or_delete_after_closing(self) -> None:
        comment = TicketComment.objects.create(
            ticket=self.ticket,
            author=self.student,
            text="Original",
        )
        self.client.force_authenticate(user=self.commandant)
        status_url = reverse(
            "tickets_api:change-status",
            kwargs={"ticket_id": self.ticket.pk},
        )

        for next_status, payload in (
            (TicketStatus.IN_PROGRESS, {}),
            (TicketStatus.DONE, {"comment": "Fixed"}),
        ):
            response = self.client.post(
                status_url,
                {"status": next_status, **payload},
                format="json",
            )

            self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.student)
        url = reverse(
            "tickets_api:comment",
            kwargs={"ticket_id": self.ticket.pk, "comment_id": comment.pk},
        )
        response = self.client.patch(url, {"text": "Changed"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        comment.refresh_from_db()
        self.assertEqual(comment.text, "Original")

        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(TicketComment.objects.filter(pk=comment.pk).exists())

    def test_create_limit_is_per_student(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        url = reverse("tickets_api:list")
        payload = {
            "category": "plumbing",
            "title": "Tap",
            "description": "The tap is leaking",
        }
        self.client.force_authenticate(user=self.student)

        for _ in range(5):
            response = self.client.post(url, payload, format="json")
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertIn("Retry-After", response.headers)

        self.client.force_authenticate(user=self.other)
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_escalation_also_notifies_for_initially_high_priority(self) -> None:
        Ticket.objects.filter(pk=self.ticket.pk).update(
            priority=TicketPriority.HIGH,
            created_at=timezone.now() - timedelta(hours=25),
        )

        task_path = "apps.tickets.tasks.notify_commandant_new_ticket.delay"
        with patch(task_path) as notify:
            with self.captureOnCommitCallbacks(execute=True):
                escalate_stale_tickets.run()
                escalate_stale_tickets.run()

        notify.assert_called_once_with(self.ticket.pk, escalated=True)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.priority, TicketPriority.HIGH)
        self.assertIsNotNone(self.ticket.escalated_at)

    def test_status_label_is_available_in_all_three_languages(self) -> None:
        for language, expected in (
            ("en", "New"),
            ("ru", "Новая"),
            ("kk", "Жаңа"),
        ):
            with self.subTest(language=language), override(language):
                self.assertEqual(self.ticket.get_status_display(), expected)

    def test_filtered_list_counts_comments_and_respects_ticket_scope(self) -> None:
        TicketComment.objects.create(
            ticket=self.ticket,
            author=self.student,
            text="The sink also makes noise.",
        )
        Ticket.objects.create(
            author=self.student,
            residency=self.ticket.residency,
            title="The internet is down",
            description="There is no connection.",
            category="internet",
            priority=TicketPriority.HIGH,
        )
        self.client.force_authenticate(user=self.student)
        url = reverse("tickets_api:list")

        response = self.client.get(
            url,
            {"status": "new", "category": "plumbing", "priority": "medium"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        result = response.data["results"][0]
        self.assertEqual(result["id"], self.ticket.pk)
        self.assertEqual(result["comments_count"], 1)
        self.assertEqual(
            self.client.get(url, {"status": "invalid"}).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        empty = self.client.get(url, {"category": "internet"})
        self.assertEqual(empty.data["results"][0]["comments_count"], 0)

    def test_comments_and_tickets_support_page_size(self) -> None:
        for text in ("First comment", "Second comment"):
            TicketComment.objects.create(
                ticket=self.ticket, author=self.student, text=text
            )
        Ticket.objects.create(
            author=self.student,
            residency=self.ticket.residency,
            title="Second ticket",
            description="The desk needs repair.",
            category="furniture",
        )
        self.client.force_authenticate(user=self.student)
        for url in (
            reverse("tickets_api:list"),
            reverse("tickets_api:comments", kwargs={"ticket_id": self.ticket.pk}),
        ):
            with self.subTest(url=url):
                response = self.client.get(url, {"page_size": 1})
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response.data["count"], 2)
                self.assertEqual(len(response.data["results"]), 1)
                self.assertIsNotNone(response.data["next"])

    def test_detail_includes_user_summaries_and_keeps_foreign_key_ids(self) -> None:
        self.client.force_authenticate(user=self.commandant)
        url = reverse("tickets_api:detail", kwargs={"ticket_id": self.ticket.pk})

        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["author"], self.student.pk)
        self.assertEqual(response.data["author_details"]["id"], self.student.pk)
        self.assertIsNone(response.data["assignee_details"])

        assignment_url = reverse(
            "tickets_api:assign",
            kwargs={"ticket_id": self.ticket.pk},
        )
        assigned = self.client.post(
            assignment_url,
            {"assigned_to": self.commandant.pk},
            format="json",
        )
        self.assertEqual(assigned.status_code, status.HTTP_200_OK)

        response = self.client.get(url)
        self.assertEqual(response.data["assigned_to"], self.commandant.pk)
        self.assertEqual(response.data["assignee_details"]["id"], self.commandant.pk)

    def test_comment_admin_is_building_scoped_and_read_only(self) -> None:
        own_comment = TicketComment.objects.create(
            ticket=self.ticket,
            author=self.student,
            text="Visible comment",
        )
        foreign_comment = TicketComment.objects.create(
            ticket=Ticket.objects.get(author=self.other),
            author=self.other,
            text="Foreign comment",
        )
        self.client.force_login(self.commandant)
        response = self.client.get(reverse("admin:tickets_ticketcomment_changelist"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        detail = reverse("admin:tickets_ticketcomment_change", args=[own_comment.pk])
        foreign_detail = reverse(
            "admin:tickets_ticketcomment_change",
            args=[foreign_comment.pk],
        )
        self.assertContains(response, detail)
        self.assertNotContains(response, foreign_detail)
        self.assertContains(self.client.get(detail), own_comment.text)

        self.assertEqual(
            self.client.post(detail, {"text": "Changed"}).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        own_comment.refresh_from_db()
        self.assertEqual(own_comment.text, "Visible comment")

    def test_seed_creates_tickets_and_comments_without_duplicates(self) -> None:
        for _ in range(2):
            call_command(
                "seed_tickets", student_email=self.student.email, stdout=StringIO()
            )
        tickets = Ticket.objects.filter(author=self.student, title__startswith="[Demo]")
        self.assertEqual(tickets.count(), 3)
        self.assertEqual(TicketComment.objects.filter(ticket__in=tickets).count(), 3)
