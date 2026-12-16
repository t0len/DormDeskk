from datetime import date
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.housing.constants import BedState, RoomGender, RoomType
from apps.housing.models import Bed, Building, Floor, Room
from apps.residency.constants import ApplicationStatus, ResidencyStatus
from apps.residency.models import HousingApplication, Residency
from apps.residency.serializers import (
    ApplicationStatusLogSerializer,
    HousingApplicationCreateSerializer,
    HousingApplicationSerializer,
    HousingApplicationUpdateSerializer,
    ResidencySerializer,
)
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

    def test_bed_after_planned_end_date(self) -> None:
        self.create_residency()

        self.assertFalse(
            bed_is_occupied(
                self.normal_bed,
                date(2027, 6, 2),
            )
        )

    def test_actual_end_date_takes_priority(self) -> None:
        residency = self.create_residency()
        residency.actual_end_date = date(2026, 12, 1)
        residency.save()

        self.assertFalse(
            bed_is_occupied(
                self.normal_bed,
                date(2026, 12, 2),
            )
        )

    def test_bed_is_vacant_after_move_out(self) -> None:
        residency = self.create_residency()
        residency.status = ResidencyStatus.ENDED
        residency.actual_end_date = date(2026, 12, 1)
        residency.save()

        self.assertFalse(
            bed_is_occupied(
                self.normal_bed,
                date(2026, 12, 2),
            )
        )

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


    def test_application_without_student_is_invalid(self) -> None:
        application = HousingApplication(
            preferred_building=self.building,
            preferred_room_type=RoomType.DOUBLE,
        )

        with self.assertRaises(ValidationError) as context:
            application.full_clean()

        self.assertIn("student", context.exception.message_dict)

    def test_residency_without_dates_is_invalid(self) -> None:
        self.create_residency()

        residency = Residency(
            student=self.other_student,
            bed=self.normal_bed,
            status=ResidencyStatus.ACTIVE,
        )

        with self.assertRaises(ValidationError) as context:
            residency.full_clean()

        self.assertIn("start_date", context.exception.message_dict)
        self.assertIn("planned_end_date", context.exception.message_dict)

    def test_move_out_before_start_date_is_invalid(self) -> None:
        residency = self.create_residency()
        residency.status = ResidencyStatus.ENDED
        residency.actual_end_date = date(2026, 8, 31)

        with self.assertRaises(ValidationError) as context:
            residency.full_clean()

        self.assertIn(
            "actual_end_date",
            context.exception.message_dict,
        )

    def test_future_move_out_date_is_invalid(self) -> None:
        from datetime import timedelta

        from django.utils import timezone

        residency = self.create_residency()
        residency.status = ResidencyStatus.ENDED
        residency.actual_end_date = (
            timezone.localdate() + timedelta(days=1)
        )

        with self.assertRaises(ValidationError) as context:
            residency.full_clean()

        self.assertIn(
            "actual_end_date",
            context.exception.message_dict,
        )

        

class ResidencySerializerTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.student = User.objects.create_user(
            email="serializer@example.com",
            password="TestPassword123!",
            first_name="Test",
            last_name="Student",
            phone="+77000000003",
            role=User.Role.STUDENT,
        )

        cls.building = Building.objects.create(
            name="Serializer Test Building",
            address="Test Address",
            is_active=True,
        )

        cls.inactive_building = Building.objects.create(
            name="Inactive Building",
            address="Test Address",
            is_active=False,
        )

    def create_application(self) -> HousingApplication:
        return HousingApplication.objects.create(
            student=self.student,
            preferred_building=self.building,
            preferred_room_type=RoomType.DOUBLE,
            comment="Original comment",
            status=ApplicationStatus.PENDING,
        )

    def get_create_serializer(
        self, building: Building
    ) -> HousingApplicationCreateSerializer:
        return HousingApplicationCreateSerializer(
            data={
                "preferred_building": building.pk,
                "preferred_room_type": RoomType.DOUBLE,
                "comment": "Test application",
            },
            context={
                "request": SimpleNamespace(user=self.student),
            },
        )

    def test_valid_application_creation(self) -> None:
        serializer = self.get_create_serializer(self.building)

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        application = serializer.save(
            student=self.student,
            status=ApplicationStatus.PENDING,
        )

        self.assertEqual(application.student, self.student)
        self.assertEqual(
            application.status,
            ApplicationStatus.PENDING,
        )

    def test_inactive_building_is_rejected(self) -> None:
        serializer = self.get_create_serializer(self.inactive_building)

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "preferred_building",
            serializer.errors,
        )

    def test_duplicate_pending_application_is_rejected(self) -> None:
        self.create_application()

        serializer = self.get_create_serializer(self.building)

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "non_field_errors",
            serializer.errors,
        )

    def test_pending_application_comment_update(self) -> None:
        application = self.create_application()

        serializer = HousingApplicationUpdateSerializer(
            instance=application,
            data={"comment": "Updated comment"},
            partial=True,
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )

        serializer.save()
        application.refresh_from_db()

        self.assertEqual(
            application.comment,
            "Updated comment",
        )

    def test_approved_application_update_is_rejected(self) -> None:
        application = self.create_application()
        application.status = ApplicationStatus.APPROVED
        application.save()

        serializer = HousingApplicationUpdateSerializer(
            instance=application,
            data={"comment": "Forbidden update"},
            partial=True,
        )

        self.assertFalse(serializer.is_valid())

    def test_application_status_cannot_be_overwritten(self) -> None:
        application = self.create_application()

        serializer = HousingApplicationUpdateSerializer(
            instance=application,
            data={
                "comment": "Updated comment",
                "status": ApplicationStatus.APPROVED,
            },
            partial=True,
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors,
        )
        self.assertNotIn(
            "status",
            serializer.validated_data,
        )

        serializer.save()
        application.refresh_from_db()

        self.assertEqual(
            application.status,
            ApplicationStatus.PENDING,
        )

    def test_application_read_serializer(self) -> None:
        application = self.create_application()
        serializer = HousingApplicationSerializer(application)

        self.assertEqual(
            serializer.data["id"],
            application.pk,
        )
        self.assertEqual(
            serializer.data["student"],
            self.student.pk,
        )
        self.assertEqual(
            serializer.data["status"],
            ApplicationStatus.PENDING,
        )

    def test_read_only_serializers(self) -> None:
        serializer_classes = (
            HousingApplicationSerializer,
            ResidencySerializer,
            ApplicationStatusLogSerializer,
        )

        for serializer_class in serializer_classes:
            with self.subTest(serializer=serializer_class.__name__):
                serializer = serializer_class()

                self.assertTrue(
                    all(field.read_only for field in serializer.fields.values())
                )
