from rest_framework import serializers
from django.contriv.auth import get_user_model

from apps.tickets.models import Ticket, TicketComment
from apps.tickets.constants import TICKET_COMMENT_MAXIMUM_LENGTH, TicketStatus

class TicketReadSerializer(serializers.ModelSeriallizer):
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

class CommentWriteSerializer(serializers.ModelSerializers):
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