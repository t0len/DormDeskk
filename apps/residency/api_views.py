from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count
from django.utils.translation import gettext_lazy as _

from apps.abstracts.rate_limit import rate_limit
from apps.residency.business import (
    approve_application,
    assign_bed,
    cancel_application,
    move_out,
    reject_application,
)
from apps.residency.constants import ApplicationStatus
from apps.residency.filters import (
    ApplicationStatusLogFilterSerializer,
    HousingApplicationFilterSerializer,
    ResidencyFilterBackend,
    ResidencyFilterSerializer,
)
from apps.residency.models import (
    ApplicationStatusLog,
    HousingApplication,
    Residency,
)
from apps.residency.pagination import ResidencyPagination
from apps.residency.permissions import (
    CanViewApplicationStatusLog,
    IsApplicationOwner,
    IsBuildingCommandantOfApplication,
    IsBuildingCommandantOfResidency,
    IsResidencyOwner,
)
from apps.residency.serializers import (
    ApplicationRejectSerializer,
    ApplicationStatusLogSerializer,
    BedAssignmentSerializer,
    HousingApplicationCreateSerializer,
    HousingApplicationSerializer,
    HousingApplicationUpdateSerializer,
    MoveOutSerializer,
    ResidencySerializer,
)
from apps.residency.services import active_residency_for
from apps.users.authentication import RedisTokenAuthentication
from apps.users.models import User
from apps.users.services import is_commandant, is_student


def execute_business_operation(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise ValidationError(detail) from exc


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

    pagination_class = ResidencyPagination

    filter_backends = [ResidencyFilterBackend]
    filter_serializer_class = HousingApplicationFilterSerializer

    def get_queryset(self):
        user = self.request.user

        queryset = (
            HousingApplication.objects.select_related(
                "student",
                "preferred_building",
                "reviewed_by",
            )
            .annotate(
                status_log_count=Count("status_logs"),
            )
            .order_by(
                "-created_at",
                "-pk",
            )
        )

        if is_student(user):
            return queryset.filter(student=user)

        if is_commandant(user):
            return queryset.filter(preferred_building__commandant=user)

        return queryset.none()

    def get_permissions(self):
        if self.action in (
            "create",
            "partial_update",
            "cancel",
        ):
            return [
                IsAuthenticated(),
                IsApplicationOwner(),
            ]

        if self.action in (
            "approve",
            "reject",
            "assign_bed",
        ):
            return [
                IsAuthenticated(),
                IsBuildingCommandantOfApplication(),
            ]

        return [
            IsAuthenticated(),
            (IsApplicationOwner | IsBuildingCommandantOfApplication)(),
        ]

    def get_serializer_class(self):
        serializer_classes = {
            "create": HousingApplicationCreateSerializer,
            "partial_update": HousingApplicationUpdateSerializer,
            "reject": ApplicationRejectSerializer,
            "assign_bed": BedAssignmentSerializer,
        }

        return serializer_classes.get(
            self.action,
            HousingApplicationSerializer,
        )

    @rate_limit(scope="user", limit=5, per="minute")
    def create(self, request, *args, **kwargs):
        try:
            with transaction.atomic():
                User.objects.select_for_update().get(pk=request.user.pk)

                serializer = self.get_serializer(data=request.data)
                serializer.is_valid(raise_exception=True)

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
        try:
            with transaction.atomic():
                application = self.get_object()

                application = HousingApplication.objects.select_for_update().get(
                    pk=application.pk
                )

                self.check_object_permissions(request, application)

                serializer = self.get_serializer(
                    application,
                    data=request.data,
                    partial=True,
                )
                serializer.is_valid(raise_exception=True)

                application = serializer.save()

        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise ValidationError(detail) from exc

        return Response(HousingApplicationSerializer(application).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        application = execute_business_operation(
            cancel_application,
            self.get_object(),
            request.user,
        )

        return Response(HousingApplicationSerializer(application).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        application = execute_business_operation(
            approve_application,
            self.get_object(),
            request.user,
        )

        return Response(HousingApplicationSerializer(application).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        application = self.get_object()

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        application = execute_business_operation(
            reject_application,
            application,
            request.user,
            serializer.validated_data["rejection_reason"],
        )

        return Response(HousingApplicationSerializer(application).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="assign-bed",
    )
    def assign_bed(self, request, pk=None):
        application = self.get_object()

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        residency = execute_business_operation(
            assign_bed,
            application,
            request.user,
            data["bed"],
            data["start_date"],
            data["planned_end_date"],
        )

        return Response(
            ResidencySerializer(residency).data,
            status=status.HTTP_201_CREATED,
        )


class ResidencyViewSet(
    ResidencyAuthenticationMixin,
    viewsets.ReadOnlyModelViewSet,
):
    serializer_class = ResidencySerializer
    permission_classes = [
        IsAuthenticated,
        IsResidencyOwner | IsBuildingCommandantOfResidency,
    ]

    pagination_class = ResidencyPagination

    filter_backends = [ResidencyFilterBackend]
    filter_serializer_class = ResidencyFilterSerializer

    def get_queryset(self):
        user = self.request.user

        queryset = Residency.objects.select_related(
            "student",
            "bed",
            "bed__room",
            "bed__room__floor",
            "bed__room__floor__building",
            "application",
        ).order_by(
            "-start_date",
            "-pk",
        )

        if is_student(user):
            return queryset.filter(student=user)

        if is_commandant(user):
            return queryset.filter(bed__room__floor__building__commandant=user)

        return queryset.none()

    def get_serializer_class(self):
        if self.action == "move_out":
            return MoveOutSerializer

        return ResidencySerializer

    @action(
        detail=False,
        methods=["get"],
        url_path="my-room",
        permission_classes=[
            IsAuthenticated,
            IsResidencyOwner,
        ],
    )
    def my_room(self, request):
        residency = active_residency_for(request.user)

        if residency is None:
            return Response(
                {"detail": _("No active residency found.")},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(ResidencySerializer(residency).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="move-out",
        permission_classes=[
            IsAuthenticated,
            IsBuildingCommandantOfResidency,
        ],
    )
    def move_out(self, request, pk=None):
        residency = self.get_object()

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        residency = execute_business_operation(
            move_out,
            residency,
            request.user,
            serializer.validated_data["actual_end_date"],
        )

        return Response(ResidencySerializer(residency).data)


class ApplicationStatusLogViewSet(
    ResidencyAuthenticationMixin,
    viewsets.ReadOnlyModelViewSet,
):
    serializer_class = ApplicationStatusLogSerializer
    permission_classes = [
        IsAuthenticated,
        CanViewApplicationStatusLog,
    ]

    filter_backends = [ResidencyFilterBackend]
    filter_serializer_class = ApplicationStatusLogFilterSerializer

    pagination_class = ResidencyPagination

    def get_queryset(self):
        user = self.request.user

        queryset = ApplicationStatusLog.objects.select_related(
            "application",
            "application__student",
            "application__preferred_building",
            "changed_by",
        ).order_by(
            "-created_at",
            "-pk",
        )

        if is_student(user):
            return queryset.filter(application__student=user)

        if is_commandant(user):
            return queryset.filter(application__preferred_building__commandant=user)

        return queryset.none()
