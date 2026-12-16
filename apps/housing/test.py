from datetime import date, timedelta
from io import StringIO

from rest_framework.test import APIClient

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.housing.constants import BedState, RoomGender, RoomType
from apps.housing.models import Bed, Building, Floor, Room
from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency
from apps.users.models import User


class HousingModelTest(TestCase):
    def setUp(self):
        self.building = Building.objects.create(
            name="Тестовый корпус",
            address="Тестовый аддресс",
        )
        self.floor = Floor.objects.create(
            building=self.building,
            number=1,
        )
        self.room = Room.objects.create(
            floor=self.floor,
            number="101",
            room_type=RoomType.DOUBLE,
            gender=RoomGender.MALE,
        )

    def test_building_str(self) -> None:
        self.assertEqual(str(self.building), "Тестовый корпус")

    def test_floor_number_must_unique_in_building(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Floor.objects.create(
                    building=self.building,
                    number=1,
                )

    def test_bed_number_must_be_unique_in_room(self) -> None:
        Bed.objects.create(
            room=self.room,
            number=1,
            state=BedState.NORMAL,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Bed.objects.create(
                    room=self.room,
                    number=1,
                    state=BedState.NORMAL,
                )

    def test_seed_command_creates_data(self) -> None:
        output = StringIO()

        call_command("seed_housing", stdout=output)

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
            f"/api/v1/housing/buildings/{self.building.pk}/",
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

        response = self.client.delete(f"/api/v1/housing/beds/{bed.pk}/")

        self.assertEqual(response.status_code, 200)

        bed.refresh_from_db()
        self.assertEqual(bed.state, BedState.OUT_OF_SERVICE)

    def test_student_can_view_but_cannot_update_building(self):
        student = User.objects.create_user(
            email="student_view@test.com",
            password="test123",
            first_name="Student",
            last_name="View",
            phone="5555555555",
            role=User.Role.STUDENT,
        )

        self.client.force_authenticate(user=student)

        response = self.client.get(
            f"/api/v1/housing/buildings/{self.building.pk}/"
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.patch(
            f"/api/v1/housing/buildings/{self.building.pk}/",
            {"name": "Изменённый корпус"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

        self.building.refresh_from_db()
        self.assertEqual(self.building.name, "Корпус B")
    def test_security_can_view_only_assigned_buildings(self):
        security = User.objects.create_user(
            email="security@test.com",
            password="test123",
            first_name="Security",
            last_name="Test",
            phone="6666666666",
            role=User.Role.SECURITY,
        )

        other_building = Building.objects.create(
            name="Другой корпус",
            address="Другой адрес",
            commandant=self.commandant_a,
        )

        self.building.security.add(security)

        self.client.force_authenticate(user=security)

        # Охрана видит назначенный корпус.
        response = self.client.get("/api/v1/housing/buildings/")

        self.assertEqual(response.status_code, 200)

        returned_ids = {
            item["id"] for item in response.data["results"]
        } if "results" in response.data else {
            item["id"] for item in response.data
        }

        self.assertIn(self.building.id, returned_ids)
        self.assertNotIn(other_building.id, returned_ids)

    def test_security_cannot_update_building(self):
        security = User.objects.create_user(
            email="security_update@test.com",
            password="test123",
            first_name="Security",
            last_name="Update",
            phone="7777777777",
            role=User.Role.SECURITY,
        )

        self.building.security.add(security)
        self.client.force_authenticate(user=security)

        response = self.client.patch(
            f"/api/v1/housing/buildings/{self.building.pk}/",
            {"name": "Изменённый корпус"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.building.refresh_from_db()
        self.assertEqual(self.building.name, "Корпус B")

    def test_commandant_cannot_retrieve_another_commandants_room(self):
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

        self.client.force_authenticate(user=self.commandant_a)

        response = self.client.get(
            f"/api/v1/housing/rooms/{room.pk}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_commandant_cannot_retrieve_another_commandants_bed(self):
        floor = Floor.objects.create(
            building=self.building,
            number=1,
        )

        room = Room.objects.create(
            floor=floor,
            number="102",
            room_type=RoomType.DOUBLE,
            gender=RoomGender.MALE,
        )

        bed = Bed.objects.create(
            room=room,
            number=1,
            state=BedState.NORMAL,
        )

        self.client.force_authenticate(user=self.commandant_a)

        response = self.client.get(
            f"/api/v1/housing/beds/{bed.pk}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_commandant_cannot_create_floor_in_another_building(self):
        self.client.force_authenticate(user=self.commandant_a)

        response = self.client.post(
            "/api/v1/housing/floors/",
            {
                "building": self.building.pk,
                "number": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            Floor.objects.filter(
                building=self.building,
                number=1,
            ).exists()
        )

    def test_commandant_cannot_create_room_in_another_building(self):
        floor = Floor.objects.create(
            building=self.building,
            number=1,
        )

        self.client.force_authenticate(user=self.commandant_a)

        response = self.client.post(
            "/api/v1/housing/rooms/",
            {
                "floor": floor.pk,
                "number": "201",
                "room_type": RoomType.DOUBLE,
                "gender": RoomGender.MALE,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            Room.objects.filter(floor=floor, number="201").exists()
        )

    def test_commandant_cannot_create_bed_in_another_building(self):
        floor = Floor.objects.create(
            building=self.building,
            number=1,
        )

        room = Room.objects.create(
            floor=floor,
            number="301",
            room_type=RoomType.DOUBLE,
            gender=RoomGender.MALE,
        )

        self.client.force_authenticate(user=self.commandant_a)

        response = self.client.post(
            "/api/v1/housing/beds/",
            {
                "room": room.pk,
                "number": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            Bed.objects.filter(room=room, number=1).exists()
        )

    def test_floor_filter_rejects_invalid_building_id(self):
        self.client.force_authenticate(user=self.commandant_b)

        response = self.client.get(
            "/api/v1/housing/floors/?building=abc"
        )

        self.assertEqual(response.status_code, 400)


    def test_room_filter_rejects_invalid_floor_id(self):
        self.client.force_authenticate(user=self.commandant_b)

        response = self.client.get(
            "/api/v1/housing/rooms/?floor=abc"
        )

        self.assertEqual(response.status_code, 400)


    def test_bed_filter_rejects_invalid_state(self):
        self.client.force_authenticate(user=self.commandant_b)

        response = self.client.get(
            "/api/v1/housing/beds/?state=invalid"
        )

        self.assertEqual(response.status_code, 400)


    def test_empty_building_can_be_deleted(self):
        self.client.force_authenticate(user=self.commandant_b)

        response = self.client.delete(
            f"/api/v1/housing/buildings/{self.building.pk}/"
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            Building.objects.filter(pk=self.building.pk).exists()
        )


    def test_building_with_rooms_is_deactivated_instead_of_deleted(self):
        floor = Floor.objects.create(
            building=self.building,
            number=1,
        )
        Room.objects.create(
            floor=floor,
            number="101",
            room_type=RoomType.DOUBLE,
            gender=RoomGender.MALE,
        )

        self.client.force_authenticate(user=self.commandant_b)

        response = self.client.delete(
            f"/api/v1/housing/buildings/{self.building.pk}/"
        )

        self.assertEqual(response.status_code, 200)

        self.building.refresh_from_db()
        self.assertFalse(self.building.is_active)
        self.assertTrue(
            Building.objects.filter(pk=self.building.pk).exists()
        )
    def test_floor_with_residency_cannot_be_deleted(self):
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
            email="floor_student@test.com",
            password="test123",
            first_name="Student",
            last_name="Floor",
            phone="8888888881",
            role=User.Role.STUDENT,
        )

        Residency.objects.create(
            student=student,
            bed=bed,
            start_date=date.today(),
            planned_end_date=date.today() + timedelta(days=30),
            status=ResidencyStatus.ACTIVE,
        )

        self.client.force_authenticate(user=self.commandant_b)

        response = self.client.delete(
            f"/api/v1/housing/floors/{floor.pk}/"
        )

        self.assertEqual(response.status_code, 400)
        self.assertTrue(Floor.objects.filter(pk=floor.pk).exists())

    def test_room_with_residency_cannot_be_deleted(self):
        floor = Floor.objects.create(
            building=self.building,
            number=1,
        )
        room = Room.objects.create(
            floor=floor,
            number="102",
            room_type=RoomType.DOUBLE,
            gender=RoomGender.MALE,
        )
        bed = Bed.objects.create(
            room=room,
            number=1,
            state=BedState.NORMAL,
        )

        student = User.objects.create_user(
            email="room_student@test.com",
            password="test123",
            first_name="Student",
            last_name="Room",
            phone="8888888882",
            role=User.Role.STUDENT,
        )

        Residency.objects.create(
            student=student,
            bed=bed,
            start_date=date.today(),
            planned_end_date=date.today() + timedelta(days=30),
            status=ResidencyStatus.ACTIVE,
        )

        self.client.force_authenticate(user=self.commandant_b)

        response = self.client.delete(
            f"/api/v1/housing/rooms/{room.pk}/"
        )

        self.assertEqual(response.status_code, 400)
        self.assertTrue(Room.objects.filter(pk=room.pk).exists())
    def test_bed_with_ended_residency_cannot_be_deleted(self):
        floor = Floor.objects.create(
            building=self.building,
            number=1,
        )
        room = Room.objects.create(
            floor=floor,
            number="103",
            room_type=RoomType.DOUBLE,
            gender=RoomGender.MALE,
        )
        bed = Bed.objects.create(
            room=room,
            number=1,
            state=BedState.NORMAL,
        )

        student = User.objects.create_user(
            email="ended_student@test.com",
            password="test123",
            first_name="Student",
            last_name="Ended",
            phone="8888888883",
            role=User.Role.STUDENT,
        )

        Residency.objects.create(
            student=student,
            bed=bed,
            start_date=date.today() - timedelta(days=30),
            planned_end_date=date.today(),
            actual_end_date=date.today(),
            status=ResidencyStatus.ENDED,
        )

        self.client.force_authenticate(user=self.commandant_b)

        response = self.client.delete(
            f"/api/v1/housing/beds/{bed.pk}/"
        )

        self.assertEqual(response.status_code, 409)
        self.assertTrue(Bed.objects.filter(pk=bed.pk).exists())