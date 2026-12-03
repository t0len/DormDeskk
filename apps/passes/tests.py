from datetime import time, timedelta
from typing import Any

from rest_framework.test import APITestCase

from django.core.cache import cache
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.test import override_settings
from django.utils import timezone

from apps.housing.constants import RoomGender
from apps.housing.models import Bed, Building, Floor, Room
from apps.passes.constants import PassStatus, PassType
from apps.passes.models import GuestPass
from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency
from apps.users.models import User


LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache"
    }
}

PASSWORD = "Strong-pass-123"
PHONE = "+77000000000"

DAY_FROM = time(10, 0)
DAY_TO = time(12, 0)

RESIDENCY_DAYS_BEFORE = 30
RESIDENCY_DAYS_AFTER = 120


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
    """Two buildings: A (commandant, guard, student) and B (the same set)."""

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
        """Save a pass straight to the DB, without the rules of clean()."""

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
        self.make_pass(days=1, status=PassStatus.CANCELLED)
        self.make_pass(days=1, status=PassStatus.REJECTED)
        self.make_pass(days=1, status=PassStatus.EXPIRED)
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
            days=RESIDENCY_DAYS_AFTER + 1
        )

        self.assert_error(
            self.build(visit_date=late),
            "visit_date",
        )
