from http import HTTPStatus
from typing import Any

from django_filters.rest_framework import FilterSet
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import Token
from rest_framework_simplejwt.views import TokenRefreshView

from django.contrib.auth import authenticate, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _

from apps.abstracts.constants import (
    RATE_LIMIT_PERIOD_MINUTE,
    RATE_LIMIT_SCOPE_USER_OR_IP,
)
from apps.abstracts.rate_limit import CacheUnavailable, rate_limit
from apps.users.constants import (
    LOGIN_RATE_LIMIT,
    OTP_REQUEST_RATE_LIMIT,
    USER_RESPONSE_KEY,
)
from apps.users.exceptions import CacheUnavailableError
from apps.users.filters import StudentProfileFilter, UserFilter
from apps.users.models import StudentProfile, User
from apps.users.pagination import UserPagination
from apps.users.permissions import (
    CanManageStudentProfile,
    IsCommandant,
    IsSelfOrCommandant,
)
from apps.users.profile_rules import (
    change_user_role,
    deactivate_user,
    delete_student_profile,
    users_with_residency_flag,
)
from apps.users.redis_access import (
    remember_preferred_language,
    store_otp,
    verify_otp,
)
from apps.users.serializers import (
    LanguageSerializer,
    LoginSerializer,
    LogoutSerializer,
    OTPRequestSerializer,
    OTPVerifySerializer,
    RegisterSerializer,
    RevocableTokenRefreshSerializer,
    StudentProfileSerializer,
    StudentProfileWriteSerializer,
    StudentSelfProfileSerializer,
    UserCreateSerializer,
    UserListSerializer,
    UserManageUpdateSerializer,
    UserSelfUpdateSerializer,
    UserSerializer,
)
from apps.users.services import is_commandant
from apps.users.tasks import queue_password_changed_email, send_otp_email
from apps.users.tokens import issue_token_pair, revoke_token

TOKEN_RESPONSE_KEY = "token"


class UsersAPIView(APIView):
    """Base view. Authenctication comes from REST_FRAMEWORK settings."""

    pagination_class = UserPagination

    def filtered_page(
        self,
        request: Request,
        queryset: QuerySet[Any],
        filterset_class: type[FilterSet],
        serializer_class: type[BaseSerializer[Any]],
    ) -> Response:
        """Filter by query params, paginate and serialize one page"""
        filterset = filterset_class(request.query_params, queryset=queryset)
        if not filterset.is_valid():
            raise ValidationError(filterset.errors)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(filterset.qs, request, view=self)
        return paginator.get_paginated_response(serializer_class(page, many=True).data)


class RegisterAPIView(UsersAPIView):
    """Creates a student account and returns a token."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        """Register the student and issue a token."""
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        remember_preferred_language(user)
        return Response(
            {USER_RESPONSE_KEY: UserSerializer(user).data, **issue_token_pair(user)},
            status=HTTPStatus.CREATED,
        )


class LoginAPIView(UsersAPIView):
    """Checks the password and returns a token."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @rate_limit(
        scope=RATE_LIMIT_SCOPE_USER_OR_IP,
        limit=LOGIN_RATE_LIMIT,
        per=RATE_LIMIT_PERIOD_MINUTE,
    )
    def post(self, request: Request) -> Response:
        """Sign the user in and issue a token."""
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = User.objects.normalize_email(serializer.validated_data["email"])
        user = authenticate(
            request=request._request,
            username=email,
            password=serializer.validated_data["password"],
        )
        if user is None or not isinstance(user, User):
            return Response(
                {"detail": _("Invalid email or password.")},
                status=HTTPStatus.BAD_REQUEST,
            )
        remember_preferred_language(user)
        return Response(
            {USER_RESPONSE_KEY: UserSerializer(user).data, **issue_token_pair(user)}
        )


class TokenRefreshAPIView(TokenRefreshView):
    """Exchanges a refresh token that was not revoked for a new access token"""

    serializer_class = RevocableTokenRefreshSerializer


class LogoutAPIView(UsersAPIView):
    """Revokes the bearer token used for this request."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        """Put both token ids into the redis revoke list"""
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if isinstance(request.auth, Token):
            revoke_token(request.auth)
        refresh = serializer.validated_data.get("refresh")
        if refresh is not None:
            revoke_token(refresh)
        return Response(status=HTTPStatus.NO_CONTENT)


class OTPRequestAPIView(UsersAPIView):
    """Sends a one-time code when the email belongs to an active user."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @rate_limit(
        scope=RATE_LIMIT_SCOPE_USER_OR_IP,
        limit=OTP_REQUEST_RATE_LIMIT,
        per=RATE_LIMIT_PERIOD_MINUTE,
    )
    def post(self, request: Request) -> Response:
        """Store a code and queue the email."""
        serializer = OTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = User.objects.normalize_email(serializer.validated_data["email"])
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None:
            try:
                code = store_otp(user.pk)
            except CacheUnavailable as exc:
                raise CacheUnavailableError from exc
            send_otp_email.delay(user.pk, code)
        return Response(
            {"detail": _("If the account exists, a code was sent.")},
            status=HTTPStatus.OK,
        )


class OTPVerifyAPIView(UsersAPIView):
    """Exchanges a valid one-time code for a token."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        """Issue a token when the code matches."""
        serializer = OTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = User.objects.normalize_email(serializer.validated_data["email"])
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        code = serializer.validated_data["code"]
        try:
            valid = user is not None and verify_otp(user.pk, code)
        except CacheUnavailable as exc:
            raise CacheUnavailableError from exc
        if user is None or not valid:
            return Response(
                {"detail": _("The code is invalid or expired.")},
                status=HTTPStatus.BAD_REQUEST,
            )
        remember_preferred_language(user)
        return Response(issue_token_pair(user))


class PasswordChangeAPIView(UsersAPIView):
    """Changes the signed-in user's password."""

    def post(self, request: Request) -> Response:
        """Save the new password and queue the notice."""
        form = PasswordChangeForm(request.user, data=request.data)
        if not form.is_valid():
            return Response(form.errors, status=HTTPStatus.BAD_REQUEST)
        user = form.save()
        update_session_auth_hash(request, user)
        queue_password_changed_email(user.pk)
        return Response(status=HTTPStatus.NO_CONTENT)


class MeAPIView(UsersAPIView):
    """Reads and updates the signed-in account."""

    permission_classes = [IsSelfOrCommandant]

    def get(self, request: Request) -> Response:
        """Return the signed-in account."""
        self.check_object_permissions(request, request.user)
        return Response(UserSerializer(request.user).data)

    def patch(self, request: Request) -> Response:
        """Update the signed-in user's name and phone."""
        self.check_object_permissions(request, request.user)
        serializer = UserSelfUpdateSerializer(
            request.user, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSerializer(request.user).data)


class LanguageAPIView(UsersAPIView):
    """Saves the signed-in user's preferred language."""

    permission_classes = [IsSelfOrCommandant]

    def post(self, request: Request) -> Response:
        """Store the language on the user and in Redis."""
        self.check_object_permissions(request, request.user)
        serializer = LanguageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request.user.preferred_language = serializer.validated_data[
            "preferred_language"
        ]
        request.user.save(update_fields=["preferred_language", "updated_at"])
        remember_preferred_language(request.user)
        return Response(UserSerializer(request.user).data)


class MeProfileAPIView(UsersAPIView):
    """Reads and updates the signed-in student's profile."""

    permission_classes = [CanManageStudentProfile]

    def get(self, request: Request) -> Response:
        """Return the signed-in student's profile."""
        profile = _own_student_profile(request)
        self.check_object_permissions(request, profile)
        return Response(StudentSelfProfileSerializer(profile).data)

    def patch(self, request: Request) -> Response:
        """Update the fields a student is allowed to change."""
        profile = _own_student_profile(request)
        self.check_object_permissions(request, profile)
        serializer = StudentSelfProfileSerializer(
            profile, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(StudentSelfProfileSerializer(profile).data)


class UserListCreateAPIView(UsersAPIView):
    """Lists accounts and lets a commandant create one."""

    permission_classes = [IsCommandant]

    def get(self, request: Request) -> Response:
        """Return a page of accounts."""
        return self.filtered_page(
            request, users_with_residency_flag(), UserFilter, UserListSerializer
        )

    def post(self, request: Request) -> Response:
        """Create an account."""
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=HTTPStatus.CREATED)


class UserDetailAPIView(UsersAPIView):
    """Reads one account. A commandant may also change the role."""

    permission_classes = [IsSelfOrCommandant]

    def get(self, request: Request, pk: int) -> Response:
        """Return one account."""
        user = self._user(request, pk)
        return Response(UserSerializer(user).data)

    def patch(self, request: Request, pk: int) -> Response:
        """Update an account. A commandant may change the role."""
        user = self._user(request, pk)
        serializer_class = (
            UserManageUpdateSerializer
            if is_commandant(request.user)
            else UserSelfUpdateSerializer
        )
        serializer = serializer_class(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data.get("role")
        if role is not None:
            try:
                change_user_role(user, role)
            except DjangoValidationError as exc:
                return Response(_validation_payload(exc), status=HTTPStatus.BAD_REQUEST)
        serializer.save()
        return Response(UserSerializer(user).data)

    def _user(self, request: Request, pk: int) -> User:
        user = get_object_or_404(User, pk=pk)
        self.check_object_permissions(request, user)
        return user


class UserDeactivateAPIView(UsersAPIView):
    """Marks an account inactive."""

    permission_classes = [IsCommandant]

    def post(self, request: Request, pk: int) -> Response:
        """Deactivate the account."""
        target = get_object_or_404(User, pk=pk)
        self.check_object_permissions(request, target)
        try:
            deactivate_user(actor=request.user, target=target)
        except DjangoValidationError as exc:
            return Response(_validation_payload(exc), status=HTTPStatus.BAD_REQUEST)
        return Response(UserSerializer(target).data)


class StudentProfileListCreateAPIView(UsersAPIView):
    """Lists student profiles and lets a commandant create one."""

    permission_classes = [IsCommandant]

    def get(self, request: Request) -> Response:
        """Return a filtered page of student profiles."""
        queryset = StudentProfile.objects.select_related("user").order_by(
            "student_number"
        )
        return self.filtered_page(
            request, queryset, StudentProfileFilter, StudentProfileSerializer
        )

    def post(self, request: Request) -> Response:
        """Create a student profile."""
        serializer = StudentProfileWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = serializer.save()
        return Response(
            StudentProfileSerializer(profile).data, status=HTTPStatus.CREATED
        )


class StudentProfileDetailAPIView(UsersAPIView):
    """Reads, updates, or deletes one student profile."""

    permission_classes = [CanManageStudentProfile]

    def get(self, request: Request, pk: int) -> Response:
        """Return one student profile."""
        profile = self._profile(request, pk)
        return Response(StudentProfileSerializer(profile).data)

    def patch(self, request: Request, pk: int) -> Response:
        """Update one student profile."""
        profile = self._profile(request, pk)
        serializer_class = (
            StudentProfileWriteSerializer
            if is_commandant(request.user)
            else StudentSelfProfileSerializer
        )
        serializer = serializer_class(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(StudentProfileSerializer(profile).data)

    def delete(self, request: Request, pk: int) -> Response:
        """Delete a profile that has no active residency."""
        profile = self._profile(request, pk)
        try:
            delete_student_profile(profile)
        except DjangoValidationError as exc:
            return Response(_validation_payload(exc), status=HTTPStatus.BAD_REQUEST)
        return Response(status=HTTPStatus.NO_CONTENT)

    def _profile(self, request: Request, pk: int) -> StudentProfile:
        profile = get_object_or_404(
            StudentProfile.objects.select_related("user"), pk=pk
        )
        self.check_object_permissions(request, profile)
        return profile


def _own_student_profile(request: Request) -> StudentProfile:
    profile = StudentProfile.objects.filter(user=request.user).first()
    if profile is None:
        raise NotFound(_("A student profile has not been created yet."))
    return profile


def _validation_payload(exc: DjangoValidationError) -> dict[str, Any] | list[str]:
    error_dict = getattr(exc, "error_dict", None)
    if error_dict:
        return exc.message_dict
    return list(exc.messages)
