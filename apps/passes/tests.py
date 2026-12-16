from datetime import datetime, time, timedelta
from http import HTTPStatus
from typing import Any
from unittest import mock

from rest_framework.test import APITestCase

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation

from apps.housing.constants import RoomGender
from apps.housing.models import Bed, Building, Floor, Room
from apps.passes import services
from apps.passes.cache import today_passes_key
from apps.passes.constants import SEED_DOCUMENT_PREFIX, PassStatus, PassType
from apps.passes.models import GuestPass
from apps.passes.schedule import EXPIRE_OVERDUE_PASSES_ENTRY
from apps.passes.tasks import (
    expire_overdue_passes,
    notify_security_approved_pass,
    notify_student_pass_decision,
)
from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency
from apps.users.models import User

LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

PASSWORD = "Strong-pass-123"
PHONE = "+77000000000"

DAY_FROM = time(10, 0)
DAY_TO = time(12, 0)

RESIDENCY_DAYS_BEFORE = 30
RESIDENCY_DAYS_AFTER = 120
FAR_VISIT_DAYS = 5

RUSSIAN = "ru"
KAZAKH = "kk"

LIST = "passes_api:guest-pass-list"
TODAY = "passes_api:guest-pass-today"


def url(action: str, pk: int) -> str:
    return reverse(f"passes_api:guest-pass-{action}", args=[pk])


def make_user(email: str, role: str) -> User:
    return User.objects.create_user(
        email=email,
        password=PASSWORD,
        first_name="Test",
        last_name=email.split("@")[0],
        phone=PHONE,
        role=role,
    )


def make_bed(name: str, commandant: User, guard: User) -> Bed:
    building = Building.objects.create(
        name=name,
        address=name,
        commandant=commandant,
    )
    building.security.add(guard)

    floor = Floor.objects.create(
        building=building,
        number=1,
    )

    room = Room.objects.create(
        floor=floor,
        number="101",
        gender=RoomGender.MALE,
    )

    return Bed.objects.create(
        room=room,
        number=1,
    )


def make_residency(student: User, bed: Bed) -> Residency:
    today = timezone.localdate()

    Residency.objects.bulk_create(
        [
            Residency(
                student=student,
                bed=bed,
                start_date=today - timedelta(days=RESIDENCY_DAYS_BEFORE),
                planned_end_date=today + timedelta(days=RESIDENCY_DAYS_AFTER),
                status=ResidencyStatus.ACTIVE,
            )
        ]
    )

    return Residency.objects.get(student=student)


@override_settings(CACHES=LOCMEM_CACHE)
class PassesTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.commandant = make_user(
            "commandant.a@dorm.kz",
            User.Role.COMMANDANT,
        )
        cls.other_commandant = make_user(
            "commandant.b@dorm.kz",
            User.Role.COMMANDANT,
        )
        cls.guard = make_user(
            "guard.a@dorm.kz",
            User.Role.SECURITY,
        )
        cls.other_guard = make_user(
            "guard.b@dorm.kz",
            User.Role.SECURITY,
        )
        cls.student = make_user(
            "student.a@dorm.kz",
            User.Role.STUDENT,
        )
        cls.other_student = make_user(
            "student.b@dorm.kz",
            User.Role.STUDENT,
        )

        cls.residency = make_residency(
            cls.student,
            make_bed("A", cls.commandant, cls.guard),
        )
        cls.other_residency = make_residency(
            cls.other_student,
            make_bed("B", cls.other_commandant, cls.other_guard),
        )

        cls.building = Building.objects.get(name="A")

    def setUp(self) -> None:
        cache.clear()

    def make_pass(
        self,
        residency: Residency | None = None,
        *,
        days: int = 1,
        status: str = PassStatus.PENDING,
        **fields: Any,
    ) -> GuestPass:
        values: dict[str, Any] = {
            "guest_name": "Aruzhan Guest",
            "document_number": "N123",
            "pass_type": PassType.DAY,
            "visit_date": timezone.localdate() + timedelta(days=days),
            "time_from": DAY_FROM,
            "time_to": DAY_TO,
            "status": status,
        }

        values.update(fields)

        return GuestPass.objects.create(
            residency=residency or self.residency,
            **values,
        )


class GuestPassRulesTest(PassesTestCase):
    def build(self, **fields: Any) -> GuestPass:
        values: dict[str, Any] = {
            "guest_name": "Dias Guest",
            "document_number": "ID-777",
            "pass_type": PassType.DAY,
            "visit_date": timezone.localdate() + timedelta(days=1),
            "time_from": DAY_FROM,
            "time_to": DAY_TO,
        }

        values.update(fields)

        return GuestPass(
            residency=self.residency,
            **values,
        )

    def assert_error(self, guest_pass: GuestPass, field: str) -> None:
        with self.assertRaises(ValidationError) as context:
            guest_pass.full_clean()

        self.assertIn(field, context.exception.message_dict)

    def test_valid_day_pass(self) -> None:
        self.build().full_clean()

    def test_day_pass_before_8(self) -> None:
        self.assert_error(
            self.build(
                time_from=time(7, 0),
                time_to=time(9, 0),
            ),
            "time_from",
        )

    def test_day_pass_after_22(self) -> None:
        self.assert_error(
            self.build(
                time_from=time(21, 0),
                time_to=time(23, 0),
            ),
            "time_from",
        )

    def test_day_pass_end_before_start(self) -> None:
        self.assert_error(
            self.build(
                time_from=time(15, 0),
                time_to=time(12, 0),
            ),
            "time_to",
        )

    def test_day_pass_needs_both_times(self) -> None:
        self.assert_error(
            self.build(time_to=None),
            "time_from",
        )

    def test_overnight_pass_needs_no_time(self) -> None:
        self.build(
            pass_type=PassType.OVERNIGHT,
            time_from=None,
            time_to=None,
        ).full_clean()

    def test_third_future_pass(self) -> None:
        self.make_pass(days=1)
        self.make_pass(
            days=2,
            status=PassStatus.APPROVED,
        )

        self.assert_error(
            self.build(
                visit_date=timezone.localdate() + timedelta(days=3),
            ),
            NON_FIELD_ERRORS,
        )

    def test_cancelled_rejected_expired_do_not_count(self) -> None:
        self.make_pass(
            days=1,
            status=PassStatus.CANCELLED,
        )
        self.make_pass(
            days=1,
            status=PassStatus.REJECTED,
        )
        self.make_pass(
            days=1,
            status=PassStatus.EXPIRED,
        )
        self.make_pass(days=2)

        self.build().full_clean()

    def test_past_visit_date(self) -> None:
        self.assert_error(
            self.build(
                visit_date=timezone.localdate() - timedelta(days=1),
            ),
            "visit_date",
        )

    def test_visit_after_residency_end(self) -> None:
        late = timezone.localdate() + timedelta(
            days=RESIDENCY_DAYS_AFTER + 1,
        )

        self.assert_error(
            self.build(visit_date=late),
            "visit_date",
        )


class GuestPassApiTest(PassesTestCase):
    def payload(self, **fields: Any) -> dict[str, Any]:
        data: dict[str, Any] = {
            "guest_name": "Dias Guest",
            "document_number": "ID-777",
            "pass_type": PassType.DAY,
            "visit_date": str(timezone.localdate() + timedelta(days=1)),
            "time_from": "10:00",
            "time_to": "12:00",
        }

        data.update(fields)

        return data

    def test_student_creates_pass(self) -> None:
        self.client.force_authenticate(self.student)

        response = self.client.post(
            reverse(LIST),
            self.payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.CREATED,
        )
        self.assertEqual(
            response.data["status"],
            PassStatus.PENDING,
        )
        self.assertEqual(
            response.data["student"],
            self.student.email,
        )

    def test_third_future_pass_is_refused(self) -> None:
        self.client.force_authenticate(self.student)

        for _ in range(2):
            self.client.post(
                reverse(LIST),
                self.payload(),
                format="json",
            )

        response = self.client.post(
            reverse(LIST),
            self.payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.BAD_REQUEST,
        )
        self.assertIn(
            "non_field_errors",
            response.data["errors"],
        )

    def test_day_pass_outside_8_22_is_refused(self) -> None:
        self.client.force_authenticate(self.student)

        response = self.client.post(
            reverse(LIST),
            self.payload(time_to="23:00"),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.BAD_REQUEST,
        )
        self.assertIn(
            "time_from",
            response.data["errors"],
        )

    def test_commandant_cannot_create(self) -> None:
        self.client.force_authenticate(self.commandant)

        response = self.client.post(
            reverse(LIST),
            self.payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.FORBIDDEN,
        )

    def test_student_does_not_see_other_student_pass(self) -> None:
        other = self.make_pass(self.other_residency)

        self.client.force_authenticate(self.student)

        self.assertEqual(
            self.client.get(url("detail", other.pk)).status_code,
            HTTPStatus.NOT_FOUND,
        )

        self.assertEqual(
            self.client.get(reverse(LIST)).data["count"],
            0,
        )

    def test_comment_changes_only_while_pending(self) -> None:
        guest_pass = self.make_pass()

        self.client.force_authenticate(self.student)

        body = {
            "student_comment": "Comes with a laptop",
        }

        response = self.client.patch(
            url("detail", guest_pass.pk),
            body,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.OK,
        )

        GuestPass.objects.filter(pk=guest_pass.pk).update(
            status=PassStatus.APPROVED,
        )

        response = self.client.patch(
            url("detail", guest_pass.pk),
            body,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.BAD_REQUEST,
        )

    def test_delete_cancels_instead_of_removing(self) -> None:
        guest_pass = self.make_pass()

        self.client.force_authenticate(self.student)

        response = self.client.delete(
            url("detail", guest_pass.pk),
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.OK,
        )

        guest_pass.refresh_from_db()

        self.assertEqual(
            guest_pass.status,
            PassStatus.CANCELLED,
        )

    def test_approved_pass_cannot_be_cancelled(self) -> None:
        guest_pass = self.make_pass(
            status=PassStatus.APPROVED,
        )

        self.client.force_authenticate(self.student)

        response = self.client.post(
            url("cancel", guest_pass.pk),
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.BAD_REQUEST,
        )

    def test_create_rate_limit(self) -> None:
        self.client.force_authenticate(self.student)

        responses = [
            self.client.post(
                reverse(LIST),
                self.payload(),
                format="json",
            )
            for _ in range(6)
        ]

        self.assertEqual(
            responses[-1].status_code,
            HTTPStatus.TOO_MANY_REQUESTS,
        )

    def test_answer_in_user_language(self) -> None:
        self.student.preferred_language = RUSSIAN
        self.student.save(
            update_fields=["preferred_language"],
        )

        guest_pass = self.make_pass()

        self.client.force_login(self.student)

        response = self.client.get(
            url("detail", guest_pass.pk),
        )

        with translation.override(RUSSIAN):
            expected = str(PassStatus.PENDING.label)

        self.assertNotEqual(
            expected,
            "Pending",
            "compile the ru catalog of passes",
        )

        self.assertEqual(
            response.data["status_display"],
            expected,
        )


class GuestPassReviewTest(PassesTestCase):
    def setUp(self) -> None:
        super().setUp()

        student_task = mock.patch.object(
            services,
            "notify_student_pass_decision",
        )
        security_task = mock.patch.object(
            services,
            "notify_security_approved_pass",
        )

        self.student_task = student_task.start()
        self.security_task = security_task.start()

        self.addCleanup(student_task.stop)
        self.addCleanup(security_task.stop)

    def post(
        self,
        user: User,
        action: str,
        guest_pass: GuestPass,
        data: dict | None = None,
    ):
        self.client.force_authenticate(user)

        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                url(action, guest_pass.pk),
                data or {},
                format="json",
            )

    def test_commandant_approves_and_tasks_are_queued(self) -> None:
        guest_pass = self.make_pass(days=1)

        response = self.post(
            self.commandant,
            "approve",
            guest_pass,
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.OK,
        )
        self.assertEqual(
            response.data["status"],
            PassStatus.APPROVED,
        )

        self.student_task.delay.assert_called_once_with(
            guest_pass.pk,
        )
        self.security_task.delay.assert_called_once_with(
            guest_pass.pk,
        )

    def test_far_visit_does_not_notify_security(self) -> None:
        guest_pass = self.make_pass(
            days=FAR_VISIT_DAYS,
        )

        self.post(
            self.commandant,
            "approve",
            guest_pass,
        )

        self.security_task.delay.assert_not_called()

    def test_commandant_of_other_building_gets_404(self) -> None:
        guest_pass = self.make_pass()

        response = self.post(
            self.other_commandant,
            "approve",
            guest_pass,
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.NOT_FOUND,
        )

    def test_guard_cannot_approve(self) -> None:
        guest_pass = self.make_pass()

        response = self.post(
            self.guard,
            "approve",
            guest_pass,
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.FORBIDDEN,
        )

    def test_reject_needs_reason(self) -> None:
        guest_pass = self.make_pass()

        response = self.post(
            self.commandant,
            "reject",
            guest_pass,
            {"rejection_reason": "  "},
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.BAD_REQUEST,
        )

        self.student_task.delay.assert_not_called()

    def test_reject_with_reason(self) -> None:
        guest_pass = self.make_pass()

        response = self.post(
            self.commandant,
            "reject",
            guest_pass,
            {"rejection_reason": "Quiet hours"},
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.OK,
        )
        self.assertEqual(
            response.data["status"],
            PassStatus.REJECTED,
        )
        self.assertEqual(
            response.data["rejection_reason"],
            "Quiet hours",
        )

        self.student_task.delay.assert_called_once_with(
            guest_pass.pk,
        )


class TodayPassesTest(PassesTestCase):
    def get_today(self, user: User):
        self.client.force_authenticate(user)
        return self.client.get(reverse(TODAY))

    def test_guard_sees_only_own_building(self) -> None:
        mine = self.make_pass(
            days=0,
            status=PassStatus.APPROVED,
        )

        self.make_pass(
            self.other_residency,
            days=0,
            status=PassStatus.APPROVED,
        )

        self.make_pass(
            days=0,
            status=PassStatus.PENDING,
        )

        response = self.get_today(self.guard)

        self.assertEqual(
            [row["id"] for row in response.data],
            [mine.pk],
        )

    def test_guard_cannot_open_pass_of_other_building(self) -> None:
        other = self.make_pass(
            self.other_residency,
            days=0,
            status=PassStatus.APPROVED,
        )

        self.client.force_authenticate(self.guard)

        response = self.client.get(
            url("detail", other.pk),
        )

        self.assertEqual(
            response.status_code,
            HTTPStatus.NOT_FOUND,
        )

    def test_student_has_no_today_list(self) -> None:
        self.assertEqual(
            self.get_today(self.student).status_code,
            HTTPStatus.FORBIDDEN,
        )

    def test_list_is_cached_and_reset_on_approve(self) -> None:
        approved = self.make_pass(
            days=0,
            status=PassStatus.APPROVED,
        )

        key = today_passes_key(self.building.pk)

        self.get_today(self.guard)

        self.assertIsNotNone(
            cache.get(key),
        )

        GuestPass.objects.filter(pk=approved.pk).update(
            guest_name="Changed",
        )

        self.assertEqual(
            self.get_today(self.guard).data[0]["guest_name"],
            approved.guest_name,
        )

        pending = self.make_pass(days=0)

        with (
            mock.patch.object(
                services,
                "notify_student_pass_decision",
            ),
            mock.patch.object(
                services,
                "notify_security_approved_pass",
            ),
            self.captureOnCommitCallbacks(execute=True),
        ):
            services.approve_pass(
                reviewer=self.commandant,
                guest_pass=pending,
            )

        self.assertIsNone(
            cache.get(key),
        )

        self.assertEqual(
            len(self.get_today(self.guard).data),
            2,
        )

    def test_list_of_yesterday_is_not_served(self) -> None:
        cache.set(
            today_passes_key(self.building.pk),
            {
                "date": "2000-01-01",
                "passes": [{"id": -1}],
            },
        )

        self.assertEqual(
            self.get_today(self.guard).data,
            [],
        )


class PassTasksTest(PassesTestCase):
    def test_student_gets_decision_in_own_language(self) -> None:
        self.student.preferred_language = KAZAKH
        self.student.save(
            update_fields=["preferred_language"],
        )

        guest_pass = self.make_pass(
            status=PassStatus.APPROVED,
        )

        self.assertTrue(
            notify_student_pass_decision(guest_pass.pk),
        )

        with translation.override(KAZAKH):
            expected = translation.gettext(
                "Your guest pass is approved",
            )

        self.assertEqual(
            mail.outbox[0].subject,
            expected,
        )
        self.assertEqual(
            mail.outbox[0].to,
            [self.student.email],
        )

    def test_pending_pass_sends_nothing(self) -> None:
        guest_pass = self.make_pass()

        self.assertFalse(
            notify_student_pass_decision(guest_pass.pk),
        )

        self.assertEqual(
            mail.outbox,
            [],
        )

    def test_guards_of_the_building_get_todays_guest(self) -> None:
        guest_pass = self.make_pass(
            days=0,
            status=PassStatus.APPROVED,
        )

        self.assertEqual(
            notify_security_approved_pass(guest_pass.pk),
            1,
        )

        self.assertEqual(
            mail.outbox[0].to,
            [self.guard.email],
        )

    def test_guards_are_not_told_about_far_visits(self) -> None:
        guest_pass = self.make_pass(
            days=FAR_VISIT_DAYS,
            status=PassStatus.APPROVED,
        )

        self.assertEqual(
            notify_security_approved_pass(guest_pass.pk),
            0,
        )

        self.assertEqual(
            mail.outbox,
            [],
        )

    def test_expire_task_marks_overdue_passes(self) -> None:
        overdue = self.make_pass(
            days=-1,
            status=PassStatus.APPROVED,
        )

        future = self.make_pass(
            days=1,
        )

        self.assertEqual(
            expire_overdue_passes(),
            1,
        )

        overdue.refresh_from_db()
        future.refresh_from_db()

        self.assertEqual(
            overdue.status,
            PassStatus.EXPIRED,
        )
        self.assertEqual(
            future.status,
            PassStatus.PENDING,
        )

    def test_day_pass_expires_after_its_end_time(self) -> None:
        self.make_pass(
            days=0,
            time_from=DAY_FROM,
            time_to=DAY_TO,
        )

        after_end = timezone.make_aware(
            datetime.combine(
                timezone.localdate(),
                time(13, 0),
            )
        )

        self.assertEqual(
            services.expire_overdue(now=after_end),
            1,
        )

    def test_expire_task_is_in_beat_schedule(self) -> None:
        self.assertIn(
            EXPIRE_OVERDUE_PASSES_ENTRY,
            settings.CELERY_BEAT_SCHEDULE,
        )


class PassListFinalTest(PassesTestCase):
    """[Final] Filters, custom paginator, annotated list, nested detail, seed."""

    def test_filter_by_status_and_type(self) -> None:
        self.make_pass(days=1)
        self.make_pass(days=2, status=PassStatus.CANCELLED)
        self.make_pass(
            days=3, pass_type=PassType.OVERNIGHT, time_from=None, time_to=None
        )
        self.client.force_authenticate(self.student)

        cancelled = self.client.get(reverse(LIST), {"status": PassStatus.CANCELLED})
        overnight = self.client.get(reverse(LIST), {"pass_type": PassType.OVERNIGHT})

        self.assertEqual(cancelled.data["count"], 1)
        self.assertEqual(overnight.data["count"], 1)

    def test_filter_by_dates_and_search(self) -> None:
        self.make_pass(days=1, guest_name="Asel Guest")
        self.make_pass(days=FAR_VISIT_DAYS, guest_name="Bolat Guest")
        self.client.force_authenticate(self.student)
        later = timezone.localdate() + timedelta(days=2)

        by_date = self.client.get(reverse(LIST), {"visit_date_from": str(later)})
        by_name = self.client.get(reverse(LIST), {"search": "asel"})

        self.assertEqual(by_date.data["results"][0]["guest_name"], "Bolat Guest")
        self.assertEqual(by_name.data["count"], 1)

    def test_page_size_is_limited(self) -> None:
        self.client.force_authenticate(self.student)

        response = self.client.get(reverse(LIST), {"page_size": 1000})

        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertIn("next", response.data)

    def test_list_uses_annotated_fields_in_one_query(self) -> None:
        for days in range(1, 3):
            self.make_pass(days=days)
        self.client.force_authenticate(self.student)

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse(LIST))

        row = response.data["results"][0]
        self.assertEqual(row["building_name"], "A")
        self.assertEqual(row["student_email"], self.student.email)
        select_passes = [q for q in queries if "passes_guestpass" in q["sql"]]
        self.assertEqual(len(select_passes), 2)  # COUNT(*) and the page

    def test_detail_has_nested_reviewer_and_guards(self) -> None:
        guest_pass = self.make_pass(
            status=PassStatus.APPROVED, reviewed_by=self.commandant
        )
        self.client.force_authenticate(self.student)

        data = self.client.get(url("detail", guest_pass.pk)).data

        self.assertEqual(data["reviewed_by"]["email"], self.commandant.email)
        self.assertEqual(data["building_security"][0]["email"], self.guard.email)

    def test_seed_command_fills_every_status(self) -> None:
        call_command("seed_passes", "--clear", stdout=mock.MagicMock())

        seeded = GuestPass.objects.filter(
            document_number__startswith=SEED_DOCUMENT_PREFIX
        )
        self.assertEqual(
            set(seeded.values_list("status", flat=True)), set(PassStatus.values)
        )
