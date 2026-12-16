from rest_framework import serializers

from django.contrib.auth import get_user_model

from apps.tickets.constants import TICKET_COMMENT_MAXIMUM_LENGTH, TicketStatus
from apps.tickets.models import Ticket, TicketComment
from apps.users.models import User


class TicketReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ticket
        fields = (
            "id",
            "author",
            "residency",
            "category",
            "title",
            "description",
            "photo",
            "priority",
            "status",
            "assigned_to",
            "closed_at",
            "created_at",
            "updated_at",
        )

        read_only_fields = fields


class TicketListSerializer(TicketReadSerializer):
    comments_count = serializers.IntegerField(read_only=True)

    class Meta(TicketReadSerializer.Meta):
        fields = (*TicketReadSerializer.Meta.fields, "comments_count")
        read_only_fields = fields


class TicketUserSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "first_name", "last_name")
        read_only_fields = fields


class TicketDetailSerializer(TicketReadSerializer):
    author_details = TicketUserSummarySerializer(source="author", read_only=True)
    assignee_details = TicketUserSummarySerializer(
        source="assigned_to",
        read_only=True,
        allow_null=True,
    )

    class Meta(TicketReadSerializer.Meta):
        fields = (
            *TicketReadSerializer.Meta.fields,
            "author_details",
            "assignee_details",
        )
        read_only_fields = fields


class TicketCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ticket
        fields = (
            "category",
            "title",
            "description",
            "photo",
            "priority",
        )


class TicketUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ticket
        fields = ("description", "photo")


class CommentReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = TicketComment
        fields = (
            "id",
            "ticket",
            "author",
            "text",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class CommentWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = TicketComment
        fields = ("text",)


class TicketStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=TicketStatus.choices)

    comment = serializers.CharField(
        required=False,
        default="",
        allow_blank=True,
        max_length=TICKET_COMMENT_MAXIMUM_LENGTH,
    )


class TicketAssignmentSerializer(serializers.Serializer):
    assigned_to = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True),
        allow_null=True,
    )
