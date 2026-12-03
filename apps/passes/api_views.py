from collections.abc import Callable
from http import HTTPStatus
from typing import Any

from rest_framework import mixins, serializers, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.settings import api_settings

from django.core.exceptions import NON_FIELD_ERRORS
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import QuerySet

from apps.passes import services
from apps.passes.constants import PassStatus
from apps.passes.models import GuestPass
from apps.passes.permissions import (
    CanReviewPass,
    IsPassOwner,
    IsSecurityOfPassBuilding,
)
from apps.passes.serializers import (
    GuestPassCommentSerializer,
    GuestPassCreateSerializer,
    GuestPassSerializer,
)
from apps.users.authentication import RedisTokenAuthentication


STATUS_QUERY_PARAM = "status"
OWNER_ACTIONS = frozenset({"create", "partial_update", "destroy"})


class GuestPassViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    GET    /passes/            list (each role sees its own part)
    POST   /passes/            student creates a pass
    GET    /passes/{id}/       one pass
    PATCH  /passes/{id}/       student changes the comment while pending
    DELETE /passes/{id}/       no delete: the pass is cancelled
    """

    authentication_classes = [
        RedisTokenAuthentication,
        SessionAuthentication,
    ]

    http_method_names = [
        "get",
        "post",
        "patch",
        "delete",
        "head",
        "options",
    ]

    def get_queryset(self) -> QuerySet[GuestPass]:
        passes = services.passes_visible_to(self.request.user)

        status = self.request.query_params.get(STATUS_QUERY_PARAM)

        if self.action == "list" and status in PassStatus.values:
            passes = passes.filter(status=status)

        return passes

    def get_permissions(self) -> list[BasePermission]:
        if self.action in OWNER_ACTIONS:
            permission_classes: list[Any] = [IsPassOwner]
        else:
            permission_classes = [
                IsPassOwner | CanReviewPass | IsSecurityOfPassBuilding
            ]

        return [
            permission()
            for permission in permission_classes
        ]

    def get_serializer_class(self) -> type[serializers.BaseSerializer]:
        return {
            "create": GuestPassCreateSerializer,
            "partial_update": GuestPassCommentSerializer,
        }.get(self.action, GuestPassSerializer)

    def create(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        guest_pass = _call(
            services.create_pass,
            student=request.user,
            data=serializer.validated_data,
        )

        return _pass_response(
            guest_pass,
            status=HTTPStatus.CREATED,
        )

    def partial_update(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        guest_pass = self.get_object()

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        guest_pass = _call(
            services.update_comment,
            guest_pass=guest_pass,
            comment=serializer.validated_data["student_comment"],
        )

        return _pass_response(guest_pass)

    def destroy(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        guest_pass = _call(
            services.cancel_pass,
            student=request.user,
            guest_pass=self.get_object(),
        )

        return _pass_response(guest_pass)


def _pass_response(
    guest_pass: GuestPass,
    status: int = HTTPStatus.OK,
) -> Response:
    return Response(
        GuestPassSerializer(guest_pass).data,
        status=status,
    )


def _call(
    service: Callable[..., GuestPass],
    **kwargs: Any,
) -> GuestPass:
    try:
        return service(**kwargs)

    except DjangoValidationError as exc:
        detail = serializers.as_serializer_error(exc)

        if NON_FIELD_ERRORS in detail:
            detail[api_settings.NON_FIELD_ERRORS_KEY] = detail.pop(
                NON_FIELD_ERRORS
            )

        raise serializers.ValidationError(detail) from exc