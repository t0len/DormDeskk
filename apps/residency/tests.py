from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.housing.constants import BedState, RoomGender, RoomType
from apps.housing.models import Bed, Building, Floor, Room
from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency
from apps.residency.services import (
    active_residency_for,
    bed_is_occupied,
)
from apps.users.models import User


class ResidencyRegressionTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.student = User.objects.create_user(
            email="student@example.com",
            password="TestPassword123!",
            first_name="Test",
            last_name="Student",
            phone="+77000000001",
            role=User.Role.STUDENT,
        )

        cls.other_student = User.objects.create_user(
            email="other@example.com",
            password="TestPassword123!",
            first_name="Other",
            last_name="Student",
            phone="+77000000002",
            role=User.Role.STUDENT,
        )

        cls.building = Building.objects.create(
            name="Test Dormitory",
            address="Test Address",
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

        cls.normal_bed = Bed.objects.create(
            room=cls.room,
            number=1,
            state=BedState.NORMAL,
        )

        cls.unavailable_bed = Bed.objects.create(
            room=cls.room,
            number=2,
            state=BedState.OUT_OF_SERVICE,
        )

        cls.start_date = date(2026, 9, 1)
        cls.end_date = date(2027, 6, 1)

    def create_residency(self) -> Residency:
        return Residency.objects.create(
            student=self.student,
            bed=self.normal_bed,
            start_date=self.start_date,
            planned_end_date=self.end_date,
            status=ResidencyStatus.ACTIVE,
        )

    def test_normal_bed_is_allowed(self) -> None:
        residency = self.create_residency()

        self.assertIsNotNone(residency.pk)
        self.assertEqual(
            residency.status,
            ResidencyStatus.ACTIVE,
        )

    def test_out_of_service_bed_is_rejected(self) -> None:
        with self.assertRaises(ValidationError) as context:
            Residency.objects.create(
                student=self.student,
                bed=self.unavailable_bed,
                start_date=self.start_date,
                planned_end_date=self.end_date,
                status=ResidencyStatus.ACTIVE,
            )

        self.assertIn("bed", context.exception.message_dict)

    def test_move_out_from_unavailable_bed(self) -> None:
        residency = self.create_residency()

        self.normal_bed.state = BedState.OUT_OF_SERVICE
        self.normal_bed.save()

        residency.status = ResidencyStatus.ENDED
        residency.actual_end_date = date(2026, 12, 1)
        residency.save()
        residency.refresh_from_db()

        self.assertEqual(
            residency.status,
            ResidencyStatus.ENDED,
        )
        self.assertEqual(
            residency.actual_end_date,
            date(2026, 12, 1),
        )

    def test_occupied_bed(self) -> None:
        self.create_residency()

        self.assertTrue(
            bed_is_occupied(
                self.normal_bed,
                date(2026, 12, 1),
            )
        )

    def test_vacant_bed(self) -> None:
        self.assertFalse(
            bed_is_occupied(
                self.normal_bed,
                date(2026, 12, 1),
            )
        )

    def test_bed_before_start_date(self) -> None:
        self.create_residency()

        self.assertFalse(
            bed_is_occupied(
                self.normal_bed,
                date(2026, 8, 31),
            )
        )

    def test_bed_on_start_date(self) -> None:
        self.create_residency()

        self.assertTrue(
            bed_is_occupied(
                self.normal_bed,
                self.start_date,
            )
        )

    def test_bed_on_planned_end_date(self) -> None:
        self.create_residency()

        self.assertTrue(
            bed_is_occupied(
                self.normal_bed,
                self.end_date,
            )
        )

    def test_active_residency_for_student(self) -> None:
        residency = self.create_residency()

        result = active_residency_for(self.student)

        self.assertEqual(result, residency)

    def test_student_without_residency(self) -> None:
        self.assertIsNone(active_residency_for(self.other_student))
