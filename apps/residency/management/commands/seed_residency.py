from datetime import timedelta
from typing import Any

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.housing.constants import BedState, RoomGender, RoomType
from apps.housing.models import Bed, Building, Floor, Room
from apps.residency.constants import ApplicationStatus, ResidencyStatus
from apps.residency.models import (
    ApplicationStatusLog,
    HousingApplication,
    Residency,
)
from apps.users.models import User


class Command(BaseCommand):
    help = "Populate Residency with demonstration data."

    def create_user(self, name: str, role: str) -> User:
        user, _ = User.objects.get_or_create(
            email=f"residency-demo-{name}@example.com",
            defaults={
                "first_name": name.title(),
                "last_name": "Demo",
                "phone": "+77000000000",
                "role": role,
                "password": make_password(None),
            },
        )
        return user

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        today = timezone.localdate()

        commandant = self.create_user(
            "commandant",
            User.Role.COMMANDANT,
        )

        building, _ = Building.objects.get_or_create(
            name="Residency Demo Building",
            defaults={
                "address": "Demo address",
                "commandant": commandant,
                "is_active": True,
            },
        )

        floor, _ = Floor.objects.get_or_create(
            building=building,
            number=1,
        )

        room, _ = Room.objects.get_or_create(
            floor=floor,
            number="101",
            defaults={
                "room_type": RoomType.DOUBLE,
                "gender": RoomGender.MALE,
            },
        )

        beds = []

        for number in (1, 2):
            bed, _ = Bed.objects.get_or_create(
                room=room,
                number=number,
                defaults={"state": BedState.NORMAL},
            )
            beds.append(bed)

        scenarios = (
            ("pending", ApplicationStatus.PENDING),
            ("active", ApplicationStatus.APPROVED),
            ("ended", ApplicationStatus.APPROVED),
            ("rejected", ApplicationStatus.REJECTED),
            ("cancelled", ApplicationStatus.CANCELLED),
        )

        for name, status in scenarios:
            student = self.create_user(
                name,
                User.Role.STUDENT,
            )

            reviewed = status in (
                ApplicationStatus.APPROVED,
                ApplicationStatus.REJECTED,
            )

            application, created = HousingApplication.objects.get_or_create(
                student=student,
                preferred_building=building,
                defaults={
                    "preferred_room_type": RoomType.DOUBLE,
                    "status": status,
                    "comment": f"Demo: {name}",
                    "reviewed_by": commandant if reviewed else None,
                    "reviewed_at": timezone.now() if reviewed else None,
                    "rejection_reason": (
                        "No available beds"
                        if status == ApplicationStatus.REJECTED
                        else ""
                    ),
                },
            )

            if not created:
                continue

            if status != ApplicationStatus.PENDING:
                ApplicationStatusLog.objects.create(
                    application=application,
                    old_status=ApplicationStatus.PENDING,
                    new_status=status,
                    changed_by=commandant if reviewed else student,
                )

            if name == "active":
                Residency.objects.create(
                    student=student,
                    application=application,
                    bed=beds[0],
                    start_date=today - timedelta(days=30),
                    planned_end_date=today + timedelta(days=90),
                    status=ResidencyStatus.ACTIVE,
                )

            if name == "ended":
                Residency.objects.create(
                    student=student,
                    application=application,
                    bed=beds[1],
                    start_date=today - timedelta(days=120),
                    planned_end_date=today - timedelta(days=10),
                    actual_end_date=today - timedelta(days=10),
                    status=ResidencyStatus.ENDED,
                )

        self.stdout.write(
            self.style.SUCCESS("Residency demo data is ready.")
        )