from django.core.management import call_command

from django.conf import settings
from django.core import mail

from apps.housing.tasks import rebuild_building_occupancy
from apps.residency.tasks import (
    flag_overdue_residencies,
    notify_application_decision,
    notify_student_move_out,
)

from rest_framework_simplejwt.tokens import AccessToken
from apps.users.tokens import revoke_token

from types import SimpleNamespace

from apps.residency.api_views import HousingApplicationViewSet
from apps.residency.serializers import HousingApplicationSerializer

from django.contrib import admin
from django.test import RequestFactory
from django.urls import reverse

from datetime import date
from unittest.mock import patch

from rest_framework import status
from rest_framework.test import APITestCase

from django.core.cache import cache
from django.test import override_settings

from apps.housing.constants import BedState, RoomGender, RoomType
from apps.housing.models import Bed, Building, Floor, Room
from apps.residency.constants import ApplicationStatus, ResidencyStatus
from apps.residency.models import (
    ApplicationStatusLog,
    HousingApplication,
    Residency,
)
from apps.users.models import User


@override_settings(
    CACHES={
        "default": {
            "BACKEND": ("django.core.cache.backends.locmem.LocMemCache"),
            "LOCATION": "residency-api-tests",
        }
    },
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class ResidencyAPITests(APITestCase):
    BASE_URL = "/residency/api/"

    def setUp(self) -> None:
        super().setUp()
        cache.clear()

    @classmethod
    def setUpTestData(cls) -> None:
        cls.student = cls.create_user("student", User.Role.STUDENT)
        cls.other_student = cls.create_user("other", User.Role.STUDENT)
        cls.commandant = cls.create_user("commandant", User.Role.COMMANDANT)
        cls.other_commandant = cls.create_user("other-commandant", User.Role.COMMANDANT)
        cls.security = cls.create_user("security", User.Role.SECURITY)

        cls.building = Building.objects.create(
            name="Building A",
            address="Test address A",
            commandant=cls.commandant,
            is_active=True,
        )

        cls.other_building = Building.objects.create(
            name="Building B",
            address="Test address B",
            commandant=cls.other_commandant,
            is_active=True,
        )

        cls.floor = Floor.objects.create(
            building=cls.building,
            number=1,
        )

        cls.room = Room.objects.create(
            floor=cls.floor,
            number="101",
            room_type=RoomType.DOUBLE,
            gender=RoomGender.MALE,
        )

        cls.bed = Bed.objects.create(
            room=cls.room,
            number=1,
            state=BedState.NORMAL,
        )

        cls.application = HousingApplication.objects.create(
            student=cls.student,
            preferred_building=cls.building,
            preferred_room_type=RoomType.DOUBLE,
            comment="Original comment",
            status=ApplicationStatus.PENDING,
        )

        cls.other_application = HousingApplication.objects.create(
            student=cls.other_student,
            preferred_building=cls.other_building,
            preferred_room_type=RoomType.DOUBLE,
            status=ApplicationStatus.PENDING,
        )

        cls.residency = Residency.objects.create(
            student=cls.student,
            bed=cls.bed,
            start_date=date(2026, 9, 1),
            planned_end_date=date(2027, 6, 1),
            status=ResidencyStatus.ACTIVE,
        )

        cls.log = ApplicationStatusLog.objects.create(
            application=cls.application,
            old_status=ApplicationStatus.PENDING,
            new_status=ApplicationStatus.APPROVED,
            changed_by=cls.commandant,
        )

    @staticmethod
    def create_user(name: str, role: str) -> User:
        return User.objects.create_user(
            email=f"{name}@example.com",
            password="TestPassword123!",
            first_name=name,
            last_name="Test",
            phone="+77000000000",
            role=role,
        )

    def application_url(self, pk: int) -> str:
        return f"{self.BASE_URL}applications/{pk}/"

    def residency_url(self, pk: int) -> str:
        return f"{self.BASE_URL}residencies/{pk}/"

    def log_url(self, pk: int) -> str:
        return f"{self.BASE_URL}status-logs/{pk}/"

    @staticmethod
    def get_items(response):
        if isinstance(response.data, dict):
            return response.data.get("results", [])
        return response.data

    def test_anonymous_access_denied(self) -> None:
        response = self.client.get(f"{self.BASE_URL}applications/")

        self.assertIn(
            response.status_code,
            (
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            ),
        )

    def test_student_lists_only_own_applications(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(f"{self.BASE_URL}applications/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        ids = [item["id"] for item in self.get_items(response)]

        self.assertIn(self.application.pk, ids)
        self.assertNotIn(self.other_application.pk, ids)

    def test_student_cannot_read_foreign_application(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(self.application_url(self.other_application.pk))

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_commandant_lists_managed_applications(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        response = self.client.get(f"{self.BASE_URL}applications/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        ids = [item["id"] for item in self.get_items(response)]

        self.assertIn(self.application.pk, ids)
        self.assertNotIn(self.other_application.pk, ids)

    def test_foreign_commandant_access_denied(self) -> None:
        self.client.force_authenticate(user=self.other_commandant)

        response = self.client.get(self.application_url(self.application.pk))

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_security_access_denied(self) -> None:
        self.client.force_authenticate(user=self.security)

        response = self.client.get(f"{self.BASE_URL}applications/")

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_student_creates_application(self) -> None:
        self.application.status = ApplicationStatus.CANCELLED
        self.application.save()

        self.client.force_authenticate(user=self.student)

        response = self.client.post(
            f"{self.BASE_URL}applications/",
            {
                "preferred_building": self.building.pk,
                "preferred_room_type": RoomType.DOUBLE,
                "comment": "New application",
                "student": self.other_student.pk,
                "status": ApplicationStatus.APPROVED,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )
        self.assertEqual(response.data["student"], self.student.pk)
        self.assertEqual(
            response.data["status"],
            ApplicationStatus.PENDING,
        )

    def test_duplicate_application_rejected(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.post(
            f"{self.BASE_URL}applications/",
            {
                "preferred_building": self.building.pk,
                "preferred_room_type": RoomType.DOUBLE,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_student_updates_comment(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.patch(
            self.application_url(self.application.pk),
            {
                "comment": "Updated comment",
                "status": ApplicationStatus.APPROVED,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.application.refresh_from_db()

        self.assertEqual(self.application.comment, "Updated comment")
        self.assertEqual(
            self.application.status,
            ApplicationStatus.PENDING,
        )

    def test_commandant_cannot_edit_student_comment(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        response = self.client.patch(
            self.application_url(self.application.pk),
            {"comment": "Forbidden update"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_application_delete_not_allowed(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.delete(self.application_url(self.application.pk))

        self.assertEqual(
            response.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def test_student_reads_own_residency(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(self.residency_url(self.residency.pk))

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_student_cannot_read_foreign_residency(self) -> None:
        self.client.force_authenticate(user=self.other_student)

        response = self.client.get(self.residency_url(self.residency.pk))

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_my_room(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(f"{self.BASE_URL}my-room/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], self.residency.pk)

    def test_my_room_without_residency(self) -> None:
        self.client.force_authenticate(user=self.other_student)

        response = self.client.get(f"{self.BASE_URL}my-room/")

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_student_reads_own_status_log(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(self.log_url(self.log.pk))

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_student_cannot_read_foreign_log(self) -> None:
        self.client.force_authenticate(user=self.other_student)

        response = self.client.get(self.log_url(self.log.pk))

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_status_log_cannot_be_deleted(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.delete(self.log_url(self.log.pk))

        self.assertIn(
            response.status_code,
            (
                status.HTTP_403_FORBIDDEN,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            ),
        )
        self.assertTrue(ApplicationStatusLog.objects.filter(pk=self.log.pk).exists())

    def test_residency_index_redirect(self) -> None:
        response = self.client.get("/residency/")

        self.assertEqual(
            response.status_code,
            status.HTTP_302_FOUND,
        )
        self.assertEqual(
            response["Location"],
            "/residency/applications/",
        )

    def test_cancel_application(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.post(
            f"{self.application_url(self.application.pk)}cancel/"
        )

        self.assertEqual(response.status_code, 200)
        self.application.refresh_from_db()
        self.assertEqual(
            self.application.status,
            ApplicationStatus.CANCELLED,
        )
        self.assertTrue(
            ApplicationStatusLog.objects.filter(
                application=self.application,
                new_status=ApplicationStatus.CANCELLED,
            ).exists()
        )

    def test_approve_application(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        with (
            patch("apps.residency.business.notify_application_decision.delay") as task,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                f"{self.application_url(self.application.pk)}approve/"
            )

        self.assertEqual(response.status_code, 200, response.data)
        self.application.refresh_from_db()
        self.assertEqual(
            self.application.status,
            ApplicationStatus.APPROVED,
        )
        self.assertIsNotNone(self.application.reviewed_at)
        task.assert_called_once_with(self.application.pk)

    def test_reject_application_without_reason(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        response = self.client.post(
            f"{self.application_url(self.application.pk)}reject/",
            {"rejection_reason": ""},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_reject_application_with_reason(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        response = self.client.post(
            f"{self.application_url(self.application.pk)}reject/",
            {"rejection_reason": "No available rooms"},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.application.refresh_from_db()
        self.assertEqual(
            self.application.status,
            ApplicationStatus.REJECTED,
        )
        self.assertEqual(
            self.application.rejection_reason,
            "No available rooms",
        )

    def test_student_cannot_approve_application(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.post(
            f"{self.application_url(self.application.pk)}approve/"
        )

        self.assertEqual(response.status_code, 403)

    def test_assign_bed(self) -> None:
        self.residency.delete()

        self.application.status = ApplicationStatus.APPROVED
        self.application.save()

        self.client.force_authenticate(user=self.commandant)

        response = self.client.post(
            f"{self.application_url(self.application.pk)}assign-bed/",
            {
                "bed": self.bed.pk,
                "start_date": "2026-09-01",
                "planned_end_date": "2027-06-01",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(
            Residency.objects.filter(
                application=self.application,
                status=ResidencyStatus.ACTIVE,
            ).exists()
        )

    def test_assign_bed_to_pending_application(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        response = self.client.post(
            f"{self.application_url(self.application.pk)}assign-bed/",
            {
                "bed": self.bed.pk,
                "start_date": "2026-09-01",
                "planned_end_date": "2027-06-01",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_move_out(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        with (
            patch("apps.residency.business.notify_student_move_out.delay") as task,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                f"{self.residency_url(self.residency.pk)}move-out/",
                {"actual_end_date": "2026-12-01"},
                format="json",
            )

        self.assertEqual(response.status_code, 200, response.data)
        self.residency.refresh_from_db()
        self.assertEqual(
            self.residency.status,
            ResidencyStatus.ENDED,
        )
        task.assert_called_once_with(self.residency.pk)

    def test_move_out_invalid_date(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        response = self.client.post(
            f"{self.residency_url(self.residency.pk)}move-out/",
            {"actual_end_date": "2026-01-01"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_application_rate_limit(self) -> None:
        self.client.force_authenticate(user=self.student)

        for _ in range(5):
            response = self.client.post(
                f"{self.BASE_URL}applications/",
                {},
                format="json",
            )
            self.assertEqual(response.status_code, 400)

        response = self.client.post(
            f"{self.BASE_URL}applications/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 429)


    def test_admin_commandant_queryset(self) -> None:
        request = RequestFactory().get("/admin/")
        request.user = self.commandant

        model_admin = admin.site._registry[HousingApplication]
        queryset = model_admin.get_queryset(request)

        self.assertIn(self.application, queryset)
        self.assertNotIn(self.other_application, queryset)

    def test_admin_security_access_denied(self) -> None:
        request = RequestFactory().get("/admin/")
        request.user = self.security

        for model in (
            HousingApplication,
            Residency,
            ApplicationStatusLog,
        ):
            model_admin = admin.site._registry[model]

            self.assertFalse(
                model_admin.has_view_permission(request)
            )
            self.assertFalse(
                model_admin.get_queryset(request).exists()
            )

    def test_admin_status_log_is_read_only(self) -> None:
        request = RequestFactory().get("/admin/")
        request.user = self.commandant

        model_admin = admin.site._registry[ApplicationStatusLog]

        self.assertTrue(
            model_admin.has_view_permission(request, self.log)
        )
        self.assertFalse(
            model_admin.has_add_permission(request)
        )
        self.assertFalse(
            model_admin.has_change_permission(request, self.log)
        )
        self.assertFalse(
            model_admin.has_delete_permission(request, self.log)
        )

    def test_admin_approve_application(self) -> None:
        self.client.force_login(self.commandant)

        url = reverse(
            "admin:residency_housingapplication_changelist"
        )

        with (
            patch(
                "apps.residency.business."
                "notify_application_decision.delay"
            ) as task,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                url,
                {
                    "action": "make_approved",
                    "_selected_action": [self.application.pk],
                    "index": 0,
                },
            )

        self.assertEqual(response.status_code, 302)

        self.application.refresh_from_db()

        self.assertEqual(
            self.application.status,
            ApplicationStatus.APPROVED,
        )
        self.assertIsNotNone(self.application.reviewed_at)
        task.assert_called_once_with(self.application.pk)

    def test_admin_move_out(self) -> None:
        self.client.force_login(self.commandant)

        url = reverse(
            "admin:residency_residency_changelist"
        )

        with (
            patch(
                "apps.residency.business."
                "rebuild_building_occupancy.delay"
            ) as cache_task,
            patch(
                "apps.residency.business."
                "notify_student_move_out.delay"
            ) as notify_task,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                url,
                {
                    "action": "evict_residents",
                    "_selected_action": [self.residency.pk],
                    "index": 0,
                },
            )

        self.assertEqual(response.status_code, 302)

        self.residency.refresh_from_db()

        self.assertEqual(
            self.residency.status,
            ResidencyStatus.ENDED,
        )
        self.assertIsNotNone(self.residency.actual_end_date)

        cache_task.assert_called_once_with(self.building.pk)
        notify_task.assert_called_once_with(self.residency.pk)

    def test_web_anonymous_redirect(self) -> None:
        response = self.client.get("/residency/applications/")

        self.assertEqual(response.status_code, 302)

    def test_web_non_student_access_denied(self) -> None:
        for user in (self.commandant, self.security):
            self.client.force_login(user)

            response = self.client.get("/residency/applications/")

            self.assertEqual(response.status_code, 403)

    def test_web_application_list(self) -> None:
        self.client.force_login(self.student)

        response = self.client.get("/residency/applications/")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "residency/application_list.html",
        )
        self.assertIn(
            self.application,
            response.context["applications"],
        )
        self.assertNotIn(
            self.other_application,
            response.context["applications"],
        )

    def test_web_create_application(self) -> None:
        self.application.status = ApplicationStatus.CANCELLED
        self.application.save()

        self.client.force_login(self.student)

        response = self.client.post(
            "/residency/applications/create/",
            {
                "preferred_building": self.building.pk,
                "preferred_room_type": RoomType.DOUBLE,
                "comment": "New web application",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.assertTrue(
            HousingApplication.objects.filter(
                student=self.student,
                comment="New web application",
                status=ApplicationStatus.PENDING,
            ).exists()
        )

    def test_web_duplicate_application(self) -> None:
        self.client.force_login(self.student)

        response = self.client.post(
            "/residency/applications/create/",
            {
                "preferred_building": self.building.pk,
                "preferred_room_type": RoomType.DOUBLE,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)

        self.assertEqual(
            HousingApplication.objects.filter(
                student=self.student,
                status=ApplicationStatus.PENDING,
            ).count(),
            1,
        )

    def test_web_cancel_application(self) -> None:
        self.client.force_login(self.student)

        response = self.client.post(
            f"/residency/applications/{self.application.pk}/cancel/"
        )

        self.assertEqual(response.status_code, 302)

        self.application.refresh_from_db()

        self.assertEqual(
            self.application.status,
            ApplicationStatus.CANCELLED,
        )

        self.assertTrue(
            ApplicationStatusLog.objects.filter(
                application=self.application,
                new_status=ApplicationStatus.CANCELLED,
            ).exists()
        )

    def test_web_foreign_application_cancel_denied(self) -> None:
        self.client.force_login(self.student)

        response = self.client.post(
            f"/residency/applications/{self.other_application.pk}/cancel/"
        )

        self.assertEqual(response.status_code, 404)

    def test_web_my_room(self) -> None:
        self.client.force_login(self.student)

        response = self.client.get("/residency/my-room/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["residency"],
            self.residency,
        )

    def test_web_my_room_without_residency(self) -> None:
        self.client.force_login(self.other_student)

        response = self.client.get("/residency/my-room/")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "residency/residency_detail.html",
        )
        self.assertIsNone(response.context.get("residency"))


    def test_filter_applications_by_status(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            f"{self.BASE_URL}applications/",
            {"status": ApplicationStatus.PENDING},
        )

        self.assertEqual(response.status_code, 200)
        ids = [item["id"] for item in self.get_items(response)]
        self.assertIn(self.application.pk, ids)

    def test_filter_foreign_application(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            f"{self.BASE_URL}applications/",
            {"preferred_building": self.other_building.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.get_items(response), [])

    def test_filter_invalid_status(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            f"{self.BASE_URL}applications/",
            {"status": "invalid"},
        )

        self.assertEqual(response.status_code, 400)

    def test_filter_invalid_building(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            f"{self.BASE_URL}applications/",
            {"preferred_building": -1},
        )

        self.assertEqual(response.status_code, 400)

    def test_filter_residencies(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            f"{self.BASE_URL}residencies/",
            {
                "building": self.building.pk,
                "status": ResidencyStatus.ACTIVE,
            },
        )

        self.assertEqual(response.status_code, 200)
        ids = [item["id"] for item in self.get_items(response)]
        self.assertIn(self.residency.pk, ids)

    def test_filter_status_logs(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            f"{self.BASE_URL}status-logs/",
            {
                "application": self.application.pk,
                "new_status": ApplicationStatus.APPROVED,
            },
        )

        self.assertEqual(response.status_code, 200)
        ids = [item["id"] for item in self.get_items(response)]
        self.assertIn(self.log.pk, ids)

    def test_detail_ignores_list_filters(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            self.application_url(self.application.pk),
            {"status": ApplicationStatus.APPROVED},
        )

        self.assertEqual(response.status_code, 200)


    def test_nested_building_details(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            self.application_url(self.application.pk),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["preferred_building"],
            self.building.pk,
        )
        self.assertEqual(
            response.data["preferred_building_details"]["name"],
            self.building.name,
        )

    def test_nested_bed_details(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            self.residency_url(self.residency.pk),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["bed_details"]["room"]["number"],
            self.room.number,
        )
        self.assertEqual(
            response.data["bed_details"]["room"]["building"]["id"],
            self.building.pk,
        )

    def test_nested_application_log_details(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            self.log_url(self.log.pk),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["application_details"]["id"],
            self.application.pk,
        )


    def test_application_status_log_count(self) -> None:
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            self.application_url(self.application.pk),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["status_log_count"],
            ApplicationStatusLog.objects.filter(
                application=self.application,
            ).count(),
        )


    def test_application_query_optimization(self) -> None:
        self.other_application.preferred_building = self.building
        self.other_application.save()

        view = HousingApplicationViewSet()
        view.request = SimpleNamespace(user=self.commandant)

        with self.assertNumQueries(1):
            data = HousingApplicationSerializer(
                view.get_queryset(),
                many=True,
            ).data

            self.assertEqual(len(data), 2)


    def test_custom_pagination(self) -> None:
        self.other_application.preferred_building = self.building
        self.other_application.save()

        self.client.force_authenticate(user=self.commandant)

        response = self.client.get(
            f"{self.BASE_URL}applications/",
            {"page": 1, "page_size": 1},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNotNone(response.data["next"])

        first_id = response.data["results"][0]["id"]

        response = self.client.get(
            f"{self.BASE_URL}applications/",
            {"page": 2, "page_size": 1},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertNotEqual(
            response.data["results"][0]["id"],
            first_id,
        )

    def test_jwt_authentication(self) -> None:
        token = AccessToken.for_user(self.student)

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

        response = self.client.get(
            f"{self.BASE_URL}applications/",
        )

        self.assertEqual(response.status_code, 200)

        ids = [item["id"] for item in self.get_items(response)]

        self.assertIn(self.application.pk, ids)
        self.assertNotIn(self.other_application.pk, ids)

    def test_revoked_jwt_is_rejected(self) -> None:
        token = AccessToken.for_user(self.student)
        revoke_token(token)

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

        response = self.client.get(
            f"{self.BASE_URL}applications/",
        )

        self.assertEqual(response.status_code, 401)

    def test_commandant_cannot_access_my_room(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        for url in (
            f"{self.BASE_URL}my-room/",
            f"{self.BASE_URL}residencies/my-room/",
        ):
            response = self.client.get(url)

            self.assertEqual(response.status_code, 403)

    def test_celery_approval_notification(self) -> None:
        self.application.status = ApplicationStatus.APPROVED
        self.application.save()

        result = notify_application_decision.apply(
            args=[self.application.pk],
            throw=True,
        ).get()

        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            [self.student.email],
        )

    def test_celery_rejection_notification(self) -> None:
        self.application.status = ApplicationStatus.REJECTED
        self.application.rejection_reason = "No available beds"
        self.application.save()

        result = notify_application_decision.apply(
            args=[self.application.pk],
            throw=True,
        ).get()

        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(
            "No available beds",
            mail.outbox[0].body,
        )

    def test_celery_move_out_notification(self) -> None:
        self.residency.status = ResidencyStatus.ENDED
        self.residency.actual_end_date = date(2026, 12, 1)
        self.residency.save()

        result = notify_student_move_out.apply(
            args=[self.residency.pk],
            throw=True,
        ).get()

        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            [self.student.email],
        )

    def test_celery_periodic_overdue_task(self) -> None:
        schedule = settings.CELERY_BEAT_SCHEDULE

        self.assertIn(
            "residency-flag-overdue-residencies",
            schedule,
        )

        with patch(
            "apps.residency.tasks.timezone.localdate",
            return_value=date(2027, 6, 2),
        ):
            result = flag_overdue_residencies.apply(
                throw=True,
            ).get()

        self.assertEqual(result, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            [self.commandant.email],
        )

    def test_web_application_rate_limit(self) -> None:
        self.client.force_login(self.student)

        for _ in range(5):
            response = self.client.post(
                "/residency/applications/create/",
                {},
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            "/residency/applications/create/",
            {},
        )

        self.assertEqual(response.status_code, 429)

    def test_occupancy_cache_after_move_out(self) -> None:
        self.client.force_authenticate(user=self.commandant)

        cache_key = (
            f"housing:building:{self.building.pk}:free_beds"
        )

        with patch(
            "apps.housing.tasks.timezone.localdate",
            return_value=date(2026, 12, 1),
        ):
            rebuild_building_occupancy.run(self.building.pk)

            self.assertEqual(cache.get(cache_key), 0)

            with (
                patch(
                    "apps.residency.business."
                    "rebuild_building_occupancy.delay",
                    side_effect=rebuild_building_occupancy.run,
                ),
                patch(
                    "apps.residency.business."
                    "notify_student_move_out.delay",
                ),
                self.captureOnCommitCallbacks(execute=True),
            ):
                response = self.client.post(
                    f"{self.residency_url(self.residency.pk)}move-out/",
                    {"actual_end_date": "2026-12-01"},
                    format="json",
                )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(cache.get(cache_key), 1)

    def test_seed_residency_command(self) -> None:
        call_command("seed_residency")
        call_command("seed_residency")

        applications = HousingApplication.objects.filter(
            student__email__startswith="residency-demo-",
        )

        self.assertEqual(applications.count(), 5)

        self.assertEqual(
            Residency.objects.filter(
                application__in=applications,
            ).count(),
            2,
        )

        self.assertEqual(
            ApplicationStatusLog.objects.filter(
                application__in=applications,
            ).count(),
            4,
        )

