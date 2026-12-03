from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override
from rest_framework import status
from rest_framework.test import APITestCase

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
    def setUpTestData(cls):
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
            residency = Residency(
                student=student,
                bed=bed,
                start_date=today - timedelta(days=1),
                planned_end_date=today + timedelta(days=10),
            )
            # Tickets use existing residencies. The Residency clean() calls bed.status.
            Residency.objects.bulk_create([residency])

            Ticket.objects.create(
                author=student,
                residency=residency,
                title="Repair request",
                description="The tap is leaking",
                category="plumbing",
            )

        cls.ticket = Ticket.objects.get(author=cls.student)

    def test_student_cannot_see_another_student_ticket(self):
        self.client.force_authenticate(user=self.other)
        response = self.client.get(reverse("tickets_api:list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = (
            response.data["results"] if isinstance(response.data, dict) else response.data
        )

        self.assertNotIn(self.ticket.pk, [row["id"] for row in results])
        detail = reverse("tickets_api:detail", kwargs={"ticket_id": self.ticket.pk})
        self.assertEqual(self.client.get(detail).status_code, status.HTTP_404_NOT_FOUND)

    def test_commandant_cannot_see_another_building_ticket(self):
        self.client.force_authenticate(user=self.other_commandant)
        url = reverse("tickets_api:detail", kwargs={"ticket_id": self.ticket.pk})
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_new_ticket_cannot_be_completed_directly(self):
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

    def test_comment_author_cannot_edit_or_delete_after_closing(self):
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

    def test_create_limit_is_per_student(self):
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

    def test_escalation_also_notifies_for_initially_high_priority(self):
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

    def test_status_label_is_available_in_all_three_languages(self):
        for language, expected in (
            ("en", "New"),
            ("ru", "Новая"),
            ("kk", "Жаңа"),
        ):
            with self.subTest(language=language), override(language):
                self.assertEqual(self.ticket.get_status_display(), expected)
