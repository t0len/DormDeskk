from collections.abc import Callable
from http import HTTPStatus
from typing import Any

from rest_framework import mixins, serializers, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.settings import api_settings

from django.core.exceptions import NON_FIELD_ERRORS
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import QuerySet

from apps.abstracts.constants import RATE_LIMIT_PERIOD_MINUTE, RATE_LIMIT_SCOPE_USER
from apps.abstracts.rate_limit import rate_limit
from apps.passes import services
from apps.passes.cache import get_today_passes
from apps.passes.constants import (
    PASS_CREATE_RATE_LIMIT,
    PASS_UPDATE_RATE_LIMIT,
)
from apps.passes.filters import GuestPassFilter
from apps.passes.models import GuestPass
from apps.passes.pagination import GuestPassPagination
from apps.passes.permissions import (
    CanReviewPass,
    IsPassOwner,
    IsSecurityOfPassBuilding,
)
from apps.passes.serializers import (
    GuestPassCommentSerializer,
    GuestPassCreateSerializer,
    GuestPassListSerializer,
    GuestPassSerializer,
    PassRejectSerializer,
    TodayPassSerializer,
)
from apps.users.authentication import RedisTokenAuthentication

OWNER_ACTIONS = frozenset(
    {
        "create",
        "partial_update",
        "destroy",
        "cancel",
    }
)

REVIEW_ACTIONS = frozenset({"approve", "reject"})
SECURITY_ACTIONS = frozenset({"today"})


class GuestPassViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    GET    /passes/               list (each role sees its own part), filters:
                                  ?status= &pass_type= &visit_date_from=
                                  &visit_date_to= &building= &search= &page_size=
    POST   /passes/               student creates a pass
    GET    /passes/{id}/          one pass
    PATCH  /passes/{id}/          student changes the comment while pending
    DELETE /passes/{id}/          no delete: the pass is cancelled
    POST   /passes/{id}/cancel/   student cancels a pending pass
    POST   /passes/{id}/approve/  commandant of the building
    POST   /passes/{id}/reject/   commandant, {"rejection_reason": "..."}
    GET    /passes/today/         guard: approved passes of today, Redis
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

    filterset_class = GuestPassFilter
    pagination_class = GuestPassPagination

    def get_queryset(self) -> QuerySet[GuestPass]:
        passes = services.passes_visible_to(self.request.user)

        if self.action == "list":
            return services.with_list_fields(passes)

        return services.with_detail_fields(passes)

    def get_permissions(self) -> list[BasePermission]:
        if self.action in OWNER_ACTIONS:
            permission_classes: list[Any] = [IsPassOwner]
        elif self.action in REVIEW_ACTIONS:
            permission_classes = [CanReviewPass]
        elif self.action in SECURITY_ACTIONS:
            permission_classes = [IsSecurityOfPassBuilding]
        else:
            permission_classes = [
                IsPassOwner | CanReviewPass | IsSecurityOfPassBuilding
            ]

        return [permission() for permission in permission_classes]

    def get_serializer_class(self) -> type[serializers.BaseSerializer]:
        return {
            "list": GuestPassListSerializer,
            "create": GuestPassCreateSerializer,
            "partial_update": GuestPassCommentSerializer,
            "reject": PassRejectSerializer,
            "today": TodayPassSerializer,
        }.get(self.action, GuestPassSerializer)

    @rate_limit(
        scope=RATE_LIMIT_SCOPE_USER,
        limit=PASS_CREATE_RATE_LIMIT,
        per=RATE_LIMIT_PERIOD_MINUTE,
    )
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

        return _pass_response(guest_pass, status=HTTPStatus.CREATED)

    @rate_limit(
        scope=RATE_LIMIT_SCOPE_USER,
        limit=PASS_UPDATE_RATE_LIMIT,
        per=RATE_LIMIT_PERIOD_MINUTE,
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
        return self._cancel(request)

    @action(detail=True, methods=["post"])
    def cancel(
        self,
        request: Request,
        pk: str | None = None,
    ) -> Response:
        return self._cancel(request)

    @action(detail=True, methods=["post"])
    def approve(
        self,
        request: Request,
        pk: str | None = None,
    ) -> Response:
        guest_pass = _call(
            services.approve_pass,
            reviewer=request.user,
            guest_pass=self.get_object(),
        )

        return _pass_response(guest_pass)

    @action(detail=True, methods=["post"])
    def reject(
        self,
        request: Request,
        pk: str | None = None,
    ) -> Response:
        guest_pass = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        guest_pass = _call(
            services.reject_pass,
            reviewer=request.user,
            guest_pass=guest_pass,
            reason=serializer.validated_data["rejection_reason"],
        )

        return _pass_response(guest_pass)

    @action(detail=False, methods=["get"])
    def today(self, request: Request) -> Response:
        rows: list[dict[str, Any]] = []

        for building in services.secured_buildings(request.user):
            rows.extend(
                get_today_passes(
                    building.pk,
                    services.today_pass_rows,
                )
            )

        return Response(self.get_serializer(rows, many=True).data)

    def _cancel(self, request: Request) -> Response:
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
            detail[api_settings.NON_FIELD_ERRORS_KEY] = detail.pop(NON_FIELD_ERRORS)

        raise serializers.ValidationError(detail) from exc
