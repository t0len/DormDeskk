import re
from http import HTTPStatus
from io import StringIO

from rest_framework.test import APITestCase

from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from apps.users.constants import (
    ACCESS_RESPONSE_KEY,
    LOGIN_RATE_LIMIT,
    OTP_CODE_LENGTH,
    REFRESH_RESPONSE_KEY,
    USERS_MAX_PAGE_SIZE,
)
from apps.users.models import StudentProfile, User

PASSWORD = "Strong-pass-2026"
LOCMEM_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
OTP_PATTERN = re.compile(rf"\b\d{{{OTP_CODE_LENGTH}}}\b")


def make_user(email: str, role: str = User.Role.STUDENT, **extra: object) -> User:
    return User.objects.create_user(
        email=email,
        password=PASSWORD,
        first_name="Test",
        last_name="User",
        phone="+77010000000",
        role=role,
        **extra,
    )


def make_student(email: str, student_number: str) -> User:
    user = make_user(email)
    StudentProfile.objects.create(
        user=user,
        student_number=student_number,
        faculty="IT",
        group="IT-1",
        course=StudentProfile.MIN_COURSE,
    )
    return user


@override_settings(CACHES=LOCMEM_CACHE)
class UsersAPITestCase(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        self.commandant = make_user("boss@test.kz", User.Role.COMMANDANT)
        self.student = make_student("student@test.kz", "S1")
        self.other_student = make_student("other@test.kz", "S2")

    def login(self, user: User) -> dict[str, str]:
        response = self.client.post(
            reverse("users_api:login"),
            {"email": user.email, "password": PASSWORD},
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        return response.data

    def use_token(self, access: str) -> None:
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")


class JWTAuthTests(UsersAPITestCase):
    def test_login_returns_jwt_pair_and_user(self) -> None:
        data = self.login(self.student)
        self.assertIn(ACCESS_RESPONSE_KEY, data)
        self.assertIn(REFRESH_RESPONSE_KEY, data)
        self.assertEqual(data["user"]["email"], self.student.email)

    def test_bearer_token_authenticates(self) -> None:
        self.use_token(self.login(self.student)[ACCESS_RESPONSE_KEY])
        response = self.client.get(reverse("users_api:me"))
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.data["email"], self.student.email)

    def test_broken_header_is_401(self) -> None:
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-jwt")
        response = self.client.get(reverse("users_api:me"))
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)

    def test_wrong_password_is_400(self) -> None:
        response = self.client.post(
            reverse("users_api:login"),
            {"email": self.student.email, "password": "wrong"},
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)

    def test_refresh_returns_new_access(self) -> None:
        tokens = self.login(self.student)
        response = self.client.post(
            reverse("users_api:token_refresh"),
            {"refresh": tokens[REFRESH_RESPONSE_KEY]},
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertIn(ACCESS_RESPONSE_KEY, response.data)

    def test_logout_revokes_access_and_refresh(self) -> None:
        tokens = self.login(self.student)
        self.use_token(tokens[ACCESS_RESPONSE_KEY])
        response = self.client.post(
            reverse("users_api:logout"),
            {"refresh": tokens[REFRESH_RESPONSE_KEY]},
        )
        self.assertEqual(response.status_code, HTTPStatus.NO_CONTENT)
        response = self.client.get(reverse("users_api:me"))
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.client.credentials()
        response = self.client.post(
            reverse("users_api:token_refresh"),
            {"refresh": tokens[REFRESH_RESPONSE_KEY]},
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)

    def test_token_of_deactivated_user_is_rejected(self) -> None:
        self.use_token(self.login(self.student)[ACCESS_RESPONSE_KEY])
        self.student.is_active = False
        self.student.save(update_fields=["is_active"])
        response = self.client.get(reverse("users_api:me"))
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)

    def test_login_rate_limit(self) -> None:
        payload = {"email": self.student.email, "password": "wrong"}
        for _attempt in range(LOGIN_RATE_LIMIT):
            self.client.post(reverse("users_api:login"), payload)
        response = self.client.post(reverse("users_api:login"), payload)
        self.assertEqual(response.status_code, HTTPStatus.TOO_MANY_REQUESTS)


class OTPTests(UsersAPITestCase):
    def request_code(self) -> str:
        response = self.client.post(
            reverse("users_api:otp_request"), {"email": self.student.email}
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        match = OTP_PATTERN.search(mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return match.group()

    def verify(self, code: str) -> HTTPStatus:
        return self.client.post(
            reverse("users_api:otp_verify"),
            {"email": self.student.email, "code": code},
        ).status_code

    def test_wrong_code_is_400(self) -> None:
        code = self.request_code()
        wrong = (
            "0" * OTP_CODE_LENGTH
            if code != "0" * OTP_CODE_LENGTH
            else "1" * OTP_CODE_LENGTH
        )
        self.assertEqual(self.verify(wrong), HTTPStatus.BAD_REQUEST)

    def test_code_works_only_once(self) -> None:
        code = self.request_code()
        self.assertEqual(self.verify(code), HTTPStatus.OK)
        self.assertEqual(self.verify(code), HTTPStatus.BAD_REQUEST)

    def test_unknown_email_does_not_reveal_account(self) -> None:
        response = self.client.post(
            reverse("users_api:otp_request"), {"email": "nobody@test.kz"}
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(len(mail.outbox), 0)


class PermissionTests(UsersAPITestCase):
    def test_student_cannot_read_other_profile(self) -> None:
        self.client.force_authenticate(self.student)
        profile = self.other_student.student_profile
        response = self.client.get(
            reverse("users_api:profile_detail", args=[profile.pk])
        )
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)

    def test_student_reads_own_profile(self) -> None:
        self.client.force_authenticate(self.student)
        response = self.client.get(reverse("users_api:me_profile"))
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.data["student_number"], "S1")

    def test_student_cannot_list_users(self) -> None:
        self.client.force_authenticate(self.student)
        response = self.client.get(reverse("users_api:list"))
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)

    def test_student_cannot_change_own_role(self) -> None:
        self.client.force_authenticate(self.student)
        self.client.patch(
            reverse("users_api:detail", args=[self.student.pk]),
            {"role": User.Role.COMMANDANT},
        )
        self.student.refresh_from_db()
        self.assertEqual(self.student.role, User.Role.STUDENT)


class DeactivationTests(UsersAPITestCase):
    def deactivate(self, actor: User, target: User) -> HTTPStatus:
        self.client.force_authenticate(actor)
        return self.client.post(
            reverse("users_api:deactivate", args=[target.pk])
        ).status_code

    def test_commandant_cannot_deactivate_self(self) -> None:
        status = self.deactivate(self.commandant, self.commandant)
        self.assertEqual(status, HTTPStatus.BAD_REQUEST)

    def test_student_cannot_deactivate(self) -> None:
        status = self.deactivate(self.student, self.other_student)
        self.assertEqual(status, HTTPStatus.FORBIDDEN)

    def test_deactivated_user_cannot_log_in(self) -> None:
        self.assertEqual(self.deactivate(self.commandant, self.student), HTTPStatus.OK)
        self.client.force_authenticate(None)
        response = self.client.post(
            reverse("users_api:login"),
            {"email": self.student.email, "password": PASSWORD},
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)


class FilterAndPaginationTests(UsersAPITestCase):
    def setUp(self) -> None:
        super().setUp()
        self.client.force_authenticate(self.commandant)

    def test_filter_by_role(self) -> None:
        response = self.client.get(
            reverse("users_api:list"), {"role": User.Role.STUDENT}
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.data["count"], 2)
        self.assertFalse(response.data["results"][0]["has_active_residency"])

    def test_search(self) -> None:
        response = self.client.get(reverse("users_api:list"), {"search": "boss"})
        self.assertEqual(response.data["count"], 1)

    def test_invalid_filter_is_400(self) -> None:
        response = self.client.get(reverse("users_api:list"), {"role": "king"})
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)

    def test_page_size_is_capped(self) -> None:
        response = self.client.get(
            reverse("users_api:list"), {"page_size": USERS_MAX_PAGE_SIZE + 1}
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        response = self.client.get(reverse("users_api:list"), {"page_size": 1})
        self.assertEqual(len(response.data["results"]), 1)

    def test_profile_filter_by_course(self) -> None:
        response = self.client.get(
            reverse("users_api:profiles"),
            {"course_min": StudentProfile.MIN_COURSE + 1},
        )
        self.assertEqual(response.data["count"], 0)


class LanguageTests(UsersAPITestCase):
    def test_answers_in_language_of_token_user(self) -> None:
        self.use_token(self.login(self.commandant)[ACCESS_RESPONSE_KEY])
        self.client.post(
            reverse("users_api:language"),
            {"preferred_language": User.PreferredLanguage.RUSSIAN},
        )
        response = self.client.post(
            reverse("users_api:deactivate", args=[self.commandant.pk])
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("Нельзя", str(response.data))


class SeedUsersTests(UsersAPITestCase):
    def test_seed_is_idempotent(self) -> None:
        options = {"commandants": 1, "security": 1, "students": 3}
        call_command("seed_users", **options, stdout=StringIO())
        call_command("seed_users", **options, stdout=StringIO())
        seeded = User.objects.exclude(
            pk__in=[self.commandant.pk, self.student.pk, self.other_student.pk]
        )
        self.assertEqual(seeded.count(), 5)
        self.assertEqual(StudentProfile.objects.filter(user__in=seeded).count(), 3)
