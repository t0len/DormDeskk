from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from apps.residency.constants import ApplicationStatus
from apps.residency.models import (
    ApplicationStatusLog,
    HousingApplication,
    Residency,
)
from apps.residency.permissions import (
    CanViewApplicationStatusLog,
    IsApplicationOwner,
    IsBuildingCommandantOfApplication,
    IsBuildingCommandantOfResidency,
    IsResidencyOwner,
)
from apps.residency.serializers import (
    ApplicationStatusLogSerializer,
    HousingApplicationCreateSerializer,
    HousingApplicationSerializer,
    HousingApplicationUpdateSerializer,
    ResidencySerializer,
)
from apps.residency.services import active_residency_for
from apps.users.authentication import RedisTokenAuthentication
from apps.users.services import is_commandant, is_student


class ResidencyAuthenticationMixin:
    authentication_classes = [
        RedisTokenAuthentication,
        SessionAuthentication,
    ]


class HousingApplicationViewSet(
    ResidencyAuthenticationMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = HousingApplicationSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        user = self.request.user

        queryset = HousingApplication.objects.select_related(
            "student",
            "preferred_building",
            "reviewed_by",
        )

        if is_student(user):
            return queryset.filter(student=user)

        if is_commandant(user):
            return queryset.filter(preferred_building__commandant=user)

        return queryset.none()

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [IsAuthenticated(), IsApplicationOwner()]

        return [
            IsAuthenticated(),
            (IsApplicationOwner | IsBuildingCommandantOfApplication)(),
        ]

    def get_serializer_class(self):
        if self.action == "create":
            return HousingApplicationCreateSerializer

        if self.action == "partial_update":
            return HousingApplicationUpdateSerializer

        return HousingApplicationSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            with transaction.atomic():
                application = serializer.save(
                    student=request.user,
                    status=ApplicationStatus.PENDING,
                )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise ValidationError(detail) from exc

        return Response(
            HousingApplicationSerializer(application).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, *args, **kwargs):
        application = self.get_object()

        serializer = self.get_serializer(
            application,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)

        try:
            application = serializer.save()
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise ValidationError(detail) from exc

        return Response(HousingApplicationSerializer(application).data)


class ResidencyViewSet(
    ResidencyAuthenticationMixin,
    viewsets.ReadOnlyModelViewSet,
):
    serializer_class = ResidencySerializer
    permission_classes = [
        IsAuthenticated,
        IsResidencyOwner | IsBuildingCommandantOfResidency,
    ]

    def get_queryset(self):
        user = self.request.user

        queryset = Residency.objects.select_related(
            "student",
            "bed",
            "bed__room",
            "bed__room__floor",
            "bed__room__floor__building",
            "application",
        )

        if is_student(user):
            return queryset.filter(student=user)

        if is_commandant(user):
            return queryset.filter(bed__room__floor__building__commandant=user)

        return queryset.none()

    @action(
        detail=False,
        methods=["get"],
        url_path="my-room",
        permission_classes=[IsAuthenticated, IsResidencyOwner],
    )
    def my_room(self, request):
        residency = active_residency_for(request.user)

        if residency is None:
            return Response(
                {"detail": _("No active residency found.")},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(self.get_serializer(residency).data)


class ApplicationStatusLogViewSet(
    ResidencyAuthenticationMixin,
    viewsets.ReadOnlyModelViewSet,
):
    serializer_class = ApplicationStatusLogSerializer
    permission_classes = [
        IsAuthenticated,
        CanViewApplicationStatusLog,
    ]

    def get_queryset(self):
        user = self.request.user

        queryset = ApplicationStatusLog.objects.select_related(
            "application",
            "application__student",
            "application__preferred_building",
            "changed_by",
        ).order_by("-created_at")

        if is_student(user):
            return queryset.filter(application__student=user)

        if is_commandant(user):
            return queryset.filter(application__preferred_building__commandant=user)

        return queryset.none()
