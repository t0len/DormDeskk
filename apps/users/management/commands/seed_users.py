from argparse import ArgumentParser
from typing import Any

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.users.constants import (
    SEED_DEFAULT_COMMANDANTS,
    SEED_DEFAULT_PASSWORD,
    SEED_DEFAULT_SECURITY,
    SEED_DEFAULT_STUDENTS,
    SEED_EMAIL_DOMAIN,
    SEED_FACULTIES,
    SEED_FIRST_NAMES,
    SEED_GROUP_PREFIX,
    SEED_LAST_NAMES,
    SEED_PHONE_DIGITS,
    SEED_PHONE_PREFIX,
    SEED_STUDENT_NUMBER_DIGITS,
    SEED_STUDENT_NUMBER_PREFIX,
)
from apps.users.models import StudentProfile, User


class Command(BaseCommand):
    help = "Fill the database with commandants, security guards and students."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--commandants", type=int, default=SEED_DEFAULT_COMMANDANTS)
        parser.add_argument("--security", type=int, default=SEED_DEFAULT_SECURITY)
        parser.add_argument("--students", type=int, default=SEED_DEFAULT_STUDENTS)
        parser.add_argument("--password", default=SEED_DEFAULT_PASSWORD)

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        password_hash = make_password(options["password"])
        counts = {
            User.Role.COMMANDANT: options["commandants"],
            User.Role.SECURITY: options["security"],
            User.Role.STUDENT: options["students"],
        }
        created = 0
        for role, count in counts.items():
            for number in range(1, count + 1):
                user, is_new = self._user(role, number, password_hash)
                created += is_new
                if role == User.Role.STUDENT:
                    self._profile(user, number)
        self.stdout.write(
            self.style.SUCCESS(
                f"Users: {created} created, "
                f"{sum(counts.values()) - created} already existed."
            )
        )

    def _user(self, role: str, number: int, password_hash: str) -> tuple[User, bool]:
        return User.objects.get_or_create(
            email=f"{role}{number}@{SEED_EMAIL_DOMAIN}",
            defaults={
                "first_name": SEED_FIRST_NAMES[number % len(SEED_FIRST_NAMES)],
                "last_name": SEED_LAST_NAMES[number % len(SEED_LAST_NAMES)],
                "phone": f"{SEED_PHONE_PREFIX}{number:0{SEED_PHONE_DIGITS}d}",
                "role": role,
                "password": password_hash,
            },
        )

    def _profile(self, user: User, number: int) -> None:
        courses = StudentProfile.MAX_COURSE - StudentProfile.MIN_COURSE + 1
        course = StudentProfile.MIN_COURSE + number % courses
        StudentProfile.objects.get_or_create(
            user=user,
            defaults={
                "student_number": (
                    f"{SEED_STUDENT_NUMBER_PREFIX}"
                    f"{number:0{SEED_STUDENT_NUMBER_DIGITS}d}"
                ),
                "faculty": SEED_FACULTIES[number % len(SEED_FACULTIES)],
                "group": f"{SEED_GROUP_PREFIX} - {course}{number % courses + 1}",
                "course": course,
            },
        )
