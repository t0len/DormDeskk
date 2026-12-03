from io import StringIO
from datetime import date, timedelta

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase

from rest_framework.test import APIClient
from apps.users.models import User

from apps.residency.models import Residency
from apps.residency.constants import ResidencyStatus

from apps.housing.constants import BedState, RoomGender, RoomType
from apps.housing.models import Bed, Building, Floor, Room


class HousingModelTest(TestCase):
    def setUp(self):
        self.building = Building.objects.create(
            name = "Тестовый корпус",
            address = "Тестовый аддресс",
        )
        self.floor = Floor.objects.create(
            building = self.building,
            number = 1,
        )
        self.room = Room.objects.create(
            floor = self.floor,
            number = "101",
            room_type = RoomType.DOUBLE,
            gender = RoomGender.MALE,
        )

    def test_building_str(self) -> None:
            self.assertEqual(str(self.building), "Тестовый корпус")

    def test_floor_number_must_unique_in_building(self) -> None:
            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    Room.objects.create(
                        floor = self.floor,
                        number = "101",
                        room_type = RoomType.DOUBLE,
                        gender = RoomGender.MALE,
                    )

    def test_bed_number_must_be_unique_in_room(self) -> None:
            Bed.objects.create(
                room = self.room,
                number = 1,
                state = BedState.NORMAL,
            )

            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    Bed.objects.create(
                        room = self.room,
                        number = 1,
                        state = BedState.NORMAL,
                    )

    def test_seed_command_creates_data(self) -> None:
            output = StringIO()

            call_command("seed_housing", stdout = output)

            self.assertEqual(Building.objects.count(), 2)
            self.assertEqual(Floor.objects.count(), 3)
            self.assertEqual(Room.objects.count(), 5)
            self.assertEqual(Bed.objects.count(), 8)

    def test_seed_command_is_idempotent(self) -> None:
            call_command("seed_housing")
            call_command("seed_housing")

            self.assertEqual(Building.objects.count(), 2)
            self.assertEqual(Floor.objects.count(), 3)
            self.assertEqual(Room.objects.count(), 5)
            self.assertEqual(Bed.objects.count(), 8)


class HousingPermissionTest(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.commandant_a = User.objects.create_user(
            email="commandant_a@test.com",
            password="test123",
            first_name="Commandant",
            last_name="A",
            phone="1111111111",
            role=User.Role.COMMANDANT,
        )

        self.commandant_b = User.objects.create_user(
            email="commandant_b@test.com",
            password="test123",
            first_name="Commandant",
            last_name="B",
            phone="2222222222",
            role=User.Role.COMMANDANT,
        )

        self.building = Building.objects.create(
            name="Корпус B",
            address="Адрес B",
            commandant=self.commandant_b,
        )

    def test_commandant_cannot_update_another_commandants_building(self):
        self.client.force_authenticate(user=self.commandant_a)

        response = self.client.patch(
            f"/api/v1/buildings/{self.building.pk}/",
            {"name": "Изменённый корпус"},
            format="json",
        )

        self.assertIn(response.status_code, [403, 404])

        self.building.refresh_from_db()
        self.assertEqual(self.building.name, "Корпус B")

    def test_occupied_bed_cannot_be_deleted(self):
        commandant = User.objects.create_user(
            email="commandant@test.com",
            password="test123",
            first_name="Commandant",
            last_name="Test",
            phone="3333333333",
            role=User.Role.COMMANDANT,
        )

        self.building.commandant = commandant
        self.building.save()

        floor = Floor.objects.create(
            building=self.building,
            number=1,
        )

        room = Room.objects.create(
            floor=floor,
            number="101",
            room_type=RoomType.DOUBLE,
            gender=RoomGender.MALE,
        )

        bed = Bed.objects.create(
            room=room,
            number=1,
            state=BedState.NORMAL,
        )

        student = User.objects.create_user(
            email="student@test.com",
            password="test123",
            first_name="Student",
            last_name="Test",
            phone="4444444444",
            role=User.Role.STUDENT,
        )

        Residency.objects.create(
            student=student,
            bed=bed,
            start_date=date.today(),
            planned_end_date=date.today() + timedelta(days=30),
            status=ResidencyStatus.ACTIVE,
        )

        self.client.force_authenticate(user=commandant)

        response = self.client.delete(
            f"/api/v1/housing/beds/{bed.pk}/"
        )

        self.assertEqual(response.status_code, 400)

        bed.refresh_from_db()
        self.assertEqual(bed.state, BedState.OUT_OF_SERVICE)