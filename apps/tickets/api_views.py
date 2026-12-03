from django.core.exceptions import ObjectDoesNotExist
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status, generics
from rest_framework.settings import api_settings
from rest_framework.exceptions import ValidationError, NotFound
from rest_framework.response import Response

from apps.tickets import serializers, services
from apps.tickets.permissions import IsCommandantOfTicketBuilding, IsTicketAuthor
from apps.abstracts.rate_limit import rate_limit


def call_service(service, **kwargs):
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

    def get_queryset(self):
        return services.tickets_visible_to(self.request.user)


class TicketListCreateView(TicketScopedView):
    serializer_class = serializers.TicketCreateSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsTicketAuthor()]
        return super().get_permissions()

    def get(self, request):
        queryset = self.get_queryset()
        page = self.paginate_queryset(queryset)
        results = page if page is not None else queryset

        data = serializers.TicketReadSerializer(
            results,
            many=True,
            context=self.get_serializer_context(),
        ).data

        if page is not None:
            return self.get_paginated_response(data)

        return Response(data)

    @rate_limit(scope="user", limit=5, per="minute")
    def post(self, request):
        serializer = serializers.TicketCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        ticket = call_service(
            services.create_ticket,
            actor=request.user,
            **serializer.validated_data,
        )

        data = serializers.TicketReadSerializer(
            ticket,
            context=self.get_serializer_context(),
        ).data

        return Response(data, status=status.HTTP_201_CREATED)


class TicketDetailView(TicketScopedView):
    serializer_class = serializers.TicketUpdateSerializer

    def get_permissions(self):
        if self.request.method == "PATCH":
            return [IsTicketAuthor()]
        return super().get_permissions()

    def get(self, request, ticket_id):
        ticket = self.get_object()

        return Response(serializers.TicketReadSerializer(
            ticket,
            context=self.get_serializer_context(),
        ).data)

    def patch(self, request, ticket_id):
        ticket = self.get_object()
        serializer = serializers.TicketUpdateSerializer(
            instance=ticket,
            data=request.data,
            partial=True,
        )

        serializer.is_valid(raise_exception=True)

        ticket = call_service(
            services.update_ticket_content,
            ticket_id=ticket.pk,
            actor=request.user,
            changes=serializer.validated_data,
        )

        return Response(serializers.TicketReadSerializer(
            ticket,
            context=self.get_serializer_context(),
        ).data)


class TicketCommentListCreateView(TicketScopedView):
    serializer_class = serializers.CommentWriteSerializer

    def get(self, request, ticket_id):
        ticket = self.get_object()
        comments = ticket.comments.all()
        page = self.paginate_queryset(comments)
        results = page if page is not None else comments
        data = serializers.CommentReadSerializer(results, many=True).data

        if page is not None:
            return self.get_paginated_response(data)

        return Response(data)

    def post(self, request, ticket_id):
        ticket = self.get_object()
        serializer = serializers.CommentWriteSerializer(data=request.data)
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

    def patch(self, request, ticket_id, comment_id):
        ticket = self.get_object()
        comment = get_object_or_404(ticket.comments, pk=comment_id)
        serializer = serializers.CommentWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = call_service(
            services.update_ticket_comment,
            ticket_id=ticket.pk,
            comment_id=comment.pk,
            actor=request.user,
            **serializer.validated_data,
        )

        return Response(serializers.CommentReadSerializer(comment).data)

    def delete(self, request, ticket_id, comment_id):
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

    def post(self, request, ticket_id):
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

        return Response(serializers.TicketReadSerializer(
            ticket,
            context=self.get_serializer_context(),
        ).data)


class TicketAssignmentView(TicketScopedView):
    permission_classes = [IsCommandantOfTicketBuilding]
    serializer_class = serializers.TicketAssignmentSerializer

    def post(self, request, ticket_id):
        ticket = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ticket = call_service(
            services.assign_ticket,
            ticket_id=ticket.pk,
            actor=request.user,
            assigned_to=serializer.validated_data["assigned_to"],
        )

        return Response(serializers.TicketReadSerializer(
            ticket,
            context=self.get_serializer_context(),
        ).data)
