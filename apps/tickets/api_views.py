from collections.abc import Callable

from rest_framework import generics, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.settings import api_settings

from django.core.exceptions import ObjectDoesNotExist
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404

from apps.abstracts.rate_limit import rate_limit
from apps.tickets import serializers, services
from apps.tickets.filters import TicketFilter
from apps.tickets.models import Ticket, TicketComment
from apps.tickets.pagination import TicketPagination
from apps.tickets.permissions import IsCommandantOfTicketBuilding, IsTicketAuthor


def call_service[ServiceResult](
    service: Callable[..., ServiceResult],
    **kwargs: object,
) -> ServiceResult:
    try:
        return service(**kwargs)
    except DjangoValidationError as error:
        detail = (
            error.message_dict
            if hasattr(error, "error_dict")
            else {api_settings.NON_FIELD_ERRORS_KEY: error.messages}
        )
        if "__all__" in detail:
            detail[api_settings.NON_FIELD_ERRORS_KEY] = detail.pop("__all__")

        raise ValidationError(detail) from error
    except ObjectDoesNotExist as error:
        raise NotFound() from error


class TicketScopedView(generics.GenericAPIView):
    permission_classes = [IsTicketAuthor | IsCommandantOfTicketBuilding]
    lookup_url_kwarg = "ticket_id"
    serializer_class = serializers.TicketReadSerializer
    pagination_class = TicketPagination

    def get_queryset(self) -> QuerySet[Ticket]:
        return services.tickets_visible_to(self.request.user)

    def list_response(
        self,
        queryset: QuerySet[Ticket] | QuerySet[TicketComment],
    ) -> Response:
        page = self.paginate_queryset(queryset)
        if page is not None:
            data = self.get_serializer(page, many=True).data
            return self.get_paginated_response(data)
        return Response(self.get_serializer(queryset, many=True).data)

    def ticket_response(
        self,
        ticket: Ticket,
        *,
        status_code: int = status.HTTP_200_OK,
    ) -> Response:
        serializer = serializers.TicketReadSerializer(
            ticket,
            context=self.get_serializer_context(),
        )
        return Response(serializer.data, status=status_code)


class TicketListCreateView(TicketScopedView):
    serializer_class = serializers.TicketListSerializer
    filterset_class = TicketFilter

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.request.method == "POST":
            return serializers.TicketCreateSerializer
        return super().get_serializer_class()

    def get_permissions(self) -> list[BasePermission]:
        if self.request.method == "POST":
            return [IsTicketAuthor()]
        return super().get_permissions()

    def get(self, request: Request) -> Response:
        queryset = self.filter_queryset(self.get_queryset())
        return self.list_response(services.with_comment_counts(queryset))

    @rate_limit(scope="user", limit=5, per="minute")
    def post(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ticket = call_service(
            services.create_ticket,
            actor=request.user,
            **serializer.validated_data,
        )
        return self.ticket_response(ticket, status_code=status.HTTP_201_CREATED)


class TicketDetailView(TicketScopedView):
    serializer_class = serializers.TicketDetailSerializer

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.request.method == "PATCH":
            return serializers.TicketUpdateSerializer
        return super().get_serializer_class()

    def get_permissions(self) -> list[BasePermission]:
        if self.request.method == "PATCH":
            return [IsTicketAuthor()]
        return super().get_permissions()

    def get(self, request: Request, ticket_id: int) -> Response:
        return Response(self.get_serializer(self.get_object()).data)

    def patch(self, request: Request, ticket_id: int) -> Response:
        ticket = self.get_object()
        serializer = self.get_serializer(ticket, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        ticket = call_service(
            services.update_ticket_content,
            ticket_id=ticket.pk,
            actor=request.user,
            changes=serializer.validated_data,
        )
        return self.ticket_response(ticket)


class TicketCommentListCreateView(TicketScopedView):
    serializer_class = serializers.CommentReadSerializer

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.request.method == "POST":
            return serializers.CommentWriteSerializer
        return super().get_serializer_class()

    def get(self, request: Request, ticket_id: int) -> Response:
        return self.list_response(self.get_object().comments.all())

    def post(self, request: Request, ticket_id: int) -> Response:
        ticket = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = call_service(
            services.add_ticket_comment,
            ticket_id=ticket.pk,
            actor=request.user,
            **serializer.validated_data,
        )
        return Response(
            serializers.CommentReadSerializer(comment).data,
            status=status.HTTP_201_CREATED,
        )


class TicketCommentDetailView(TicketScopedView):
    serializer_class = serializers.CommentWriteSerializer

    def patch(self, request: Request, ticket_id: int, comment_id: int) -> Response:
        ticket = self.get_object()
        comment = get_object_or_404(ticket.comments, pk=comment_id)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = call_service(
            services.update_ticket_comment,
            ticket_id=ticket.pk,
            comment_id=comment.pk,
            actor=request.user,
            **serializer.validated_data,
        )
        return Response(serializers.CommentReadSerializer(comment).data)

    def delete(self, request: Request, ticket_id: int, comment_id: int) -> Response:
        ticket = self.get_object()
        call_service(
            services.delete_ticket_comment,
            ticket_id=ticket.pk,
            comment_id=comment_id,
            actor=request.user,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class TicketStatusView(TicketScopedView):
    permission_classes = [IsCommandantOfTicketBuilding]
    serializer_class = serializers.TicketStatusSerializer

    def post(self, request: Request, ticket_id: int) -> Response:
        ticket = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ticket = call_service(
            services.change_ticket_status,
            ticket_id=ticket.pk,
            actor=request.user,
            new_status=serializer.validated_data["status"],
            comment=serializer.validated_data["comment"],
        )
        return self.ticket_response(ticket)


class TicketAssignmentView(TicketScopedView):
    permission_classes = [IsCommandantOfTicketBuilding]
    serializer_class = serializers.TicketAssignmentSerializer

    def post(self, request: Request, ticket_id: int) -> Response:
        ticket = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ticket = call_service(
            services.assign_ticket,
            ticket_id=ticket.pk,
            actor=request.user,
            assigned_to=serializer.validated_data["assigned_to"],
        )
        return self.ticket_response(ticket)
