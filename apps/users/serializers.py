from typing import Any

from rest_framework import serializers
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext_lazy as _

from apps.users.forms import StudentRegistrationForm
from apps.users.models import StudentProfile, User
from apps.users.tokens import token_is_revoked


class StudentProfileSerializer(serializers.ModelSerializer[StudentProfile]):
    """Reads and validates a student profile"""

    class Meta:
        model = StudentProfile
        fields = ("id", "user", "student_number", "faculty", "group", "course")
        read_only_fields = ("id", "user")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instance = self.instance
        user = attrs.get("user")
        if instance is not None and isinstance(instance, StudentProfile):
            user = instance.user
        if user is None:
            return attrs
        profile = (
            instance
            if isinstance(instance, StudentProfile)
            else StudentProfile(user=user)
        )
        for field_name, value in attrs.items():
            if field_name == "user":
                continue
            setattr(profile, field_name, value)
        try:
            profile.full_clean()
        except DjangoValidationError as exc:
            error_dict = getattr(exc, "error_dict", None)
            if error_dict:
                raise serializers.ValidationError(exc.message_dict) from exc
            raise serializers.ValidationError(exc.messages) from exc
        return attrs


class StudentProfileWriteSerializer(StudentProfileSerializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all())

    class Meta(StudentProfileSerializer.Meta):
        read_only_fields = ("id",)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.instance is not None:
            self.fields["user"].read_only = True


class StudentSelfProfileSerializer(serializers.ModelSerializer[StudentProfile]):
    class Meta:
        model = StudentProfile
        fields = ("id", "student_number", "faculty", "group", "course")
        read_only_fields = ("id", "student_number", "faculty")


class UserSerializer(serializers.ModelSerializer[User]):
    student_profile = StudentProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "role",
            "preferred_language",
            "is_active",
            "student_profile",
        )
        read_only_fields = fields


class UserListSerializer(UserSerializer):
    """List row with a value annotated by the queryset"""

    has_active_residency = serializers.BooleanField(read_only=True)

    class Meta(UserSerializer.Meta):
        fields = (*UserSerializer.Meta.fields, "has_active_residency")
        read_only_fields = fields


class UserSelfUpdateSerializer(serializers.ModelSerializer[User]):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "phone")
        extra_kwargs = {
            "first_name": {"max_length": User.NAME_MAX_LENGTH},
            "last_name": {"max_length": User.NAME_MAX_LENGTH},
            "phone": {"max_length": User.PHONE_MAX_LENGTH},
        }


class UserManageUpdateSerializer(UserSelfUpdateSerializer):
    class Meta(UserSelfUpdateSerializer.Meta):
        fields = ("first_name", "last_name", "phone", "role")


class UserCreateSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=User.NAME_MAX_LENGTH)
    last_name = serializers.CharField(max_length=User.NAME_MAX_LENGTH)
    phone = serializers.CharField(max_length=User.PHONE_MAX_LENGTH)
    role = serializers.ChoiceField(choices=User.Role.choices)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_email(self, value: str) -> str:

        email = User.objects.normalize_email(value)
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError(
                _("A user with this email already exists")
            )
        return email

    def validate_password(self, value: str) -> str:

        password_validation.validate_password(value)
        return value

    def create(self, validated_data: dict[str, Any]) -> User:

        return User.objects.create_user(
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data["first_name"],
            last_name=validated_data["last_name"],
            phone=validated_data["phone"],
            role=validated_data["role"],
        )

    def update(self, instance: User, validated_data: dict[str, Any]) -> User:

        raise NotImplementedError


class RegisterSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=User.NAME_MAX_LENGTH)
    last_name = serializers.CharField(max_length=User.NAME_MAX_LENGTH)
    phone = serializers.CharField(max_length=User.PHONE_MAX_LENGTH)
    password1 = serializers.CharField(write_only=True, trim_whitespace=False)
    password2 = serializers.CharField(write_only=True, trim_whitespace=False)
    student_number = serializers.CharField(
        max_length=StudentProfile.STUDENT_NUMBER_MAX_LENGTH
    )
    faculty = serializers.CharField(max_length=StudentProfile.FACULTY_MAX_LENGTH)
    group = serializers.CharField(max_length=StudentProfile.GROUP_MAX_LENGTH)
    course = serializers.IntegerField(
        min_value=StudentProfile.MIN_COURSE, max_value=StudentProfile.MAX_COURSE
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        form = StudentRegistrationForm(data=attrs)

        if not form.is_valid():
            raise serializers.ValidationError(form.errors)
        self._form = form
        return attrs

    def create(self, validated_data: dict[str, Any]) -> User:

        return self._form.save()

    def update(self, instance: User, validated_data: dict[str, Any]) -> User:

        raise NotImplementedError


class LoginSerializer(serializers.Serializer[dict[str, str]]):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class OTPRequestSerializer(serializers.Serializer[dict[str, str]]):
    email = serializers.EmailField()


class OTPVerifySerializer(serializers.Serializer[dict[str, str]]):
    email = serializers.EmailField()
    code = serializers.CharField()


class LanguageSerializer(serializers.Serializer[dict[str, str]]):
    preferred_language = serializers.ChoiceField(choices=User.PreferredLanguage.choices)


class RevocableTokenRefreshSerializer(TokenRefreshSerializer):
    """Refuses a refresh token that logout already revoked"""

    def validate(self, attrs: dict[str, Any]) -> dict[str, str]:
        if token_is_revoked(RefreshToken(attrs["refresh"])):
            raise serializers.ValidationError(
                {"refresh": _("The token has been revoked")}
            )
        return super().validate(attrs)


class LogoutSerializer(serializers.Serializer[dict[str, str]]):
    refresh = serializers.CharField(required=False)

    def validate_refresh(self, value: str) -> RefreshToken:
        try:
            return RefreshToken(value)
        except TokenError as exc:
            raise serializers.ValidationError(
                _("The token is invalid or expired")
            ) from exc
