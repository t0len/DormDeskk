from rest_framework import serializers

from apps.tickets.models import Ticket, TicketComment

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