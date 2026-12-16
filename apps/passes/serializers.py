from typing import Any

from rest_framework import serializers

from apps.passes.constants import (
    COMMENT_MAX_LENGTH,
    REJECTION_REASON_MAX_LENGTH,
    PassType,
)
from apps.passes.models import GuestPass
from apps.users.models import User


class UserShortSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "email", "first_name", "last_name")
        read_only_fields = fields


class GuestPassListSerializer(serializers.ModelSerializer):
    student_email = serializers.EmailField(read_only=True)
    building_name = serializers.CharField(read_only=True)
    room_number = serializers.CharField(read_only=True)
    pass_type_display = serializers.CharField(
        source="get_pass_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = GuestPass
        fields = (
            "id",
            "guest_name",
            "pass_type",
            "pass_type_display",
            "visit_date",
            "time_from",
            "time_to",
            "status",
            "status_display",
            "student_email",
            "building_name",
            "room_number",
        )
        read_only_fields = fields


class GuestPassSerializer(serializers.ModelSerializer):
    student = serializers.EmailField(source="residency.student.email", read_only=True)
    building = serializers.CharField(
        source="residency.bed.room.floor.building.name", read_only=True
    )
    room = serializers.CharField(source="residency.bed.room.number", read_only=True)
    pass_type_display = serializers.CharField(
        source="get_pass_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    reviewed_by = UserShortSerializer(read_only=True)
    building_security = UserShortSerializer(
        source="residency.bed.room.floor.building.security",
        many=True,
        read_only=True,
    )

    class Meta:
        model = GuestPass
        fields = (
            "id",
            "student",
            "building",
            "room",
            "guest_name",
            "document_number",
            "pass_type",
            "pass_type_display",
            "visit_date",
            "time_from",
            "time_to",
            "status",
            "status_display",
            "student_comment",
            "rejection_reason",
            "reviewed_by",
            "building_security",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class GuestPassCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = GuestPass
        fields = (
            "guest_name",
            "document_number",
            "pass_type",
            "visit_date",
            "time_from",
            "time_to",
            "student_comment",
        )


class GuestPassCommentSerializer(serializers.Serializer):
    student_comment = serializers.CharField(
        allow_blank=True, max_length=COMMENT_MAX_LENGTH
    )


class PassRejectSerializer(serializers.Serializer):
    rejection_reason = serializers.CharField(max_length=REJECTION_REASON_MAX_LENGTH)


class TodayPassSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    guest_name = serializers.CharField()
    document_number = serializers.CharField()
    pass_type = serializers.CharField()
    pass_type_display = serializers.SerializerMethodField()
    time_from = serializers.TimeField(allow_null=True)
    time_to = serializers.TimeField(allow_null=True)
    building_id = serializers.IntegerField()
    building_name = serializers.CharField()
    room_number = serializers.CharField()
    student_email = serializers.EmailField()

    def get_pass_type_display(self, row: dict[str, Any]) -> str:
        return str(PassType(row["pass_type"]).label)
