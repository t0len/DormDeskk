"""User accounts and student profiles"""

from typing import Any

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db.models import (
    CASCADE,
    BooleanField,
    CharField,
    EmailField,
    Index,
    OneToOneField,
    PositiveSmallIntegerField,
    TextChoices,
)
from django.utils.translation import gettext as gettext_runtime
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import TimeStampedModel


class UserManager(BaseUserManager["User"]):
    """Creates users and superusers by email"""

    def create_user(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> "User":
        if not email:
            raise ValueError(gettext_runtime("An email is required"))
        email = self.normalize_email(email)
        extra_fields.setdefault("preferred_language", User.DEFAULT_LANGUAGE)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> "User":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.COMMANDANT)
        if extra_fields.get("is_staff") is not True:
            raise ValueError(gettext_runtime("Superuser must have is_staff=True."))
        if extra_fields.get("is_superuser") is not True:
            raise ValueError(gettext_runtime("Superuser must have is_superuser=True."))
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, TimeStampedModel):
    """Dormitory account, Login is the email address"""

    NAME_MAX_LENGTH = 150
    PHONE_MAX_LENGTH = 20
    ROLE_MAX_LENGTH = 20

    class Role(TextChoices):
        STUDENT = "student", _("student")
        COMMANDANT = "commandant", _("commandant")
        SECURITY = "security", _("security")

    class PreferredLanguage(TextChoices):
        ENGLISH = "en", _("English")
        RUSSIAN = "ru", _("Russian")
        KAZAKH = "kk", _("Kazakh")

    PREFERRED_LANGUAGE_MAX_LENGTH = max(
        len(language.value) for language in PreferredLanguage
    )

    DEFAULT_LANGUAGE = PreferredLanguage.ENGLISH
    STAFF_ROLES = frozenset({Role.COMMANDANT, Role.SECURITY})

    email = EmailField(_("email"), unique=True)
    first_name = CharField(_("first name"), max_length=NAME_MAX_LENGTH)
    last_name = CharField(_("last name"), max_length=NAME_MAX_LENGTH)
    phone = CharField(_("phone"), max_length=PHONE_MAX_LENGTH)
    role = CharField(
        _("role"),
        max_length=ROLE_MAX_LENGTH,
        choices=Role.choices,
        default=Role.STUDENT,
    )
    preferred_language = CharField(
        _("preferred language"),
        max_length=PREFERRED_LANGUAGE_MAX_LENGTH,
        choices=PreferredLanguage.choices,
        default=DEFAULT_LANGUAGE,
    )
    is_active = BooleanField(_("active"), default=True)
    is_staff = BooleanField(_("staff status"), default=False)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name", "phone"]

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        ordering = ["email"]
        indexes = [Index(fields=["role", "is_active"], name="users_role_active_idx")]

    def __str__(self) -> str:
        return f"{self.last_name} {self.first_name} ({self.email})"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.role in self.STAFF_ROLES:
            self.is_staff = True
        elif not self.is_superuser:
            self.is_staff = False
        super().save(*args, **kwargs)

    def has_perm(self, perm: str, obj: Any | None = None) -> bool:
        if self.is_active and self.role in self.STAFF_ROLES:
            return True
        return super().has_perm(perm, obj)

    def has_module_perms(self, app_label: str) -> bool:
        if self.is_active and self.role in self.STAFF_ROLES:
            return True
        return super().has_module_perms(app_label)


class StudentProfile(TimeStampedModel):
    """Study card that belongs only to a student"""

    STUDENT_NUMBER_MAX_LENGTH = 32
    FACULTY_MAX_LENGTH = 128
    GROUP_MAX_LENGTH = 32
    MIN_COURSE = 1
    MAX_COURSE = 4

    user = OneToOneField(
        User,
        on_delete=CASCADE,
        related_name="student_profile",
        verbose_name=_("user"),
    )
    student_number = CharField(
        _("student number"), max_length=STUDENT_NUMBER_MAX_LENGTH, unique=True
    )

    faculty = CharField(_("faculty"), max_length=FACULTY_MAX_LENGTH)
    group = CharField(_("group"), max_length=GROUP_MAX_LENGTH)
    course = PositiveSmallIntegerField(
        _("course"),
        validators=[MinValueValidator(MIN_COURSE), MaxValueValidator(MAX_COURSE)],
    )

    class Meta:
        verbose_name = _("student profile")
        verbose_name_plural = _("student profiles")
        ordering = ["student_number"]

    def __str__(self) -> str:
        return f"{self.student_number} — {self.user.last_name}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.full_clean()
        super().save(*args, **kwargs)

    def clean(self) -> None:
        super().clean()
        if self.user_id and self.user.role != User.Role.STUDENT:
            raise ValidationError(
                gettext_runtime(
                    "The user must have the role of 'student' "
                    "to create a student profile."
                )
            )
        if self.course is not None and not (
            self.MIN_COURSE <= self.course <= self.MAX_COURSE
        ):
            raise ValidationError(
                {
                    "course": gettext_runtime("Course must be from %(min)s to %(max)s.")
                    % {"min": self.MIN_COURSE, "max": self.MAX_COURSE}
                }
            )
