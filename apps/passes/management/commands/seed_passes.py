from argparse import ArgumentParser
from datetime import date, time, timedelta
from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.passes.cache import invalidate_today_passes
from apps.passes.constants import (
    SEED_DOCUMENT_PREFIX,
    SEED_PASSES_PER_RESIDENCY,
    PassStatus,
    PassType,
)
from apps.passes.models import GuestPass
from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency

SEED_GUESTS = (
    "Aliya Nurlanovna",
    "Daniyar Serikovich",
    "Ivan Petrov",
    "Madina Askarovna",
    "Timur Bolatovich",
)
REJECTION_REASON = "The guest document is not valid."
DAY_FROM = time(10, 0)
DAY_TO = time(20, 0)


class Command(BaseCommand):
    help = "[Final] Fill guest passes of every status for active residencies."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--per-residency",
            type=int,
            default=SEED_PASSES_PER_RESIDENCY,
            help="How many passes to create for every active residency.",
        )
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Delete the passes made by this command before seeding.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        residencies = list(
            Residency.objects.filter(status=ResidencyStatus.ACTIVE).select_related(
                "student", "bed__room__floor__building"
            )
        )

        if not residencies:
            self.stdout.write(
                self.style.WARNING(
                    "No active residencies: seed users, housing and residency first."
                )
            )
            return

        with transaction.atomic():
            if options["clear"]:
                deleted, _ = GuestPass.objects.filter(
                    document_number__startswith=SEED_DOCUMENT_PREFIX
                ).delete()
                self.stdout.write(f"Deleted seeded passes: {deleted}")

            passes = [
                self._make_pass(residency, number)
                for residency in residencies
                for number in range(options["per_residency"])
            ]
            GuestPass.objects.bulk_create(passes)

        for building_id in {r.bed.room.floor.building_id for r in residencies}:
            invalidate_today_passes(building_id)

        self.stdout.write(
            self.style.SUCCESS(
                f"Passes created: {len(passes)} for {len(residencies)} residencies."
            )
        )

    def _make_pass(self, residency: Residency, number: int) -> GuestPass:
        """Round robin over the statuses so every status has rows."""
        today = timezone.localdate()
        building = residency.bed.room.floor.building
        variants: list[tuple[PassStatus, date]] = [
            (PassStatus.APPROVED, today),
            (PassStatus.PENDING, today + timedelta(days=1)),
            (PassStatus.REJECTED, today + timedelta(days=2)),
            (PassStatus.CANCELLED, today + timedelta(days=3)),
            (PassStatus.EXPIRED, today - timedelta(days=1)),
        ]
        status, visit_date = variants[number % len(variants)]
        reviewed = status in (PassStatus.APPROVED, PassStatus.REJECTED)
        overnight = status == PassStatus.CANCELLED

        return GuestPass(
            residency=residency,
            guest_name=SEED_GUESTS[number % len(SEED_GUESTS)],
            document_number=f"{SEED_DOCUMENT_PREFIX}{residency.pk}-{number}",
            pass_type=PassType.OVERNIGHT if overnight else PassType.DAY,
            visit_date=visit_date,
            time_from=None if overnight else DAY_FROM,
            time_to=None if overnight else DAY_TO,
            status=status,
            reviewed_by=building.commandant if reviewed else None,
            rejection_reason=(
                REJECTION_REASON if status == PassStatus.REJECTED else ""
            ),
        )
