from rest_framework import serializers

from django.utils.translation import gettext_lazy as _

from apps.housing.models import Bed, Building, Room
from apps.residency.constants import ApplicationStatus
from apps.residency.models import (
    ApplicationStatusLog,
    HousingApplication,
    Residency,
)


class BuildingSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Building
        fields = ("id", "name", "address")
        read_only_fields = fields


class RoomSummarySerializer(serializers.ModelSerializer):
    building = BuildingSummarySerializer(
        source="floor.building",
        read_only=True,
    )
    floor_number = serializers.IntegerField(
        source="floor.number",
        read_only=True,
    )

    class Meta:
        model = Room
        fields = (
            "id",
            "number",
            "room_type",
            "floor_number",
            "building",
        )
        read_only_fields = fields


class BedSummarySerializer(serializers.ModelSerializer):
    room = RoomSummarySerializer(read_only=True)

    class Meta:
        model = Bed
        fields = (
            "id",
            "number",
            "state",
            "room",
        )
        read_only_fields = fields


class ApplicationSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = HousingApplication
        fields = ("id", "status")
        read_only_fields = fields


class HousingApplicationSerializer(serializers.ModelSerializer):
    """Read-only representation of a housing application."""

    preferred_building_details = BuildingSummarySerializer(
        source="preferred_building",
        read_only=True,
    )

    status_log_count = serializers.SerializerMethodField()

    def get_status_log_count(
        self,
        obj: HousingApplication,
    ) -> int:
        count = getattr(obj, "status_log_count", None)

        if count is not None:
            return count

        return obj.status_logs.count()

    class Meta:
        model = HousingApplication
        fields = (
            "id",
            "student",
            "preferred_building",
            "preferred_room_type",
            "comment",
            "status",
            "reviewed_by",
            "reviewed_at",
            "rejection_reason",
            "created_at",
            "updated_at",
            "preferred_building_details",
            "status_log_count",
        )
        read_only_fields = fields


class HousingApplicationCreateSerializer(serializers.ModelSerializer):
    """Validate data submitted by a student."""

    class Meta:
        model = HousingApplication
        fields = (
            "preferred_building",
            "preferred_room_type",
            "comment",
        )

    def validate_preferred_building(self, building):
        if not building.is_active:
            raise serializers.ValidationError(
                _("Applications can only be submitted to active buildings.")
            )
        return building

    def validate(self, attrs):
        student = self.context["request"].user

        if HousingApplication.objects.filter(
            student=student,
            status=ApplicationStatus.PENDING,
        ).exists():
            raise serializers.ValidationError(
                _("You already have a pending housing application.")
            )

        return attrs


class HousingApplicationUpdateSerializer(serializers.ModelSerializer):
    """Allow students to update only the application comment."""

    class Meta:
        model = HousingApplication
        fields = ("comment",)

    def validate(self, attrs):
        if self.instance.status != ApplicationStatus.PENDING:
            raise serializers.ValidationError(
                _("Only pending applications can be updated.")
            )

        return attrs


class ResidencySerializer(serializers.ModelSerializer):
    """Read-only representation of a student residency."""

    bed_details = BedSummarySerializer(
        source="bed",
        read_only=True,
    )

    class Meta:
        model = Residency
        fields = (
            "id",
            "student",
            "bed",
            "application",
            "start_date",
            "planned_end_date",
            "actual_end_date",
            "status",
            "created_at",
            "updated_at",
            "bed_details",
        )
        read_only_fields = fields


class ApplicationStatusLogSerializer(serializers.ModelSerializer):
    """Read-only application status history."""

    application_details = ApplicationSummarySerializer(
        source="application",
        read_only=True,
    )

    class Meta:
        model = ApplicationStatusLog
        fields = (
            "id",
            "application",
            "old_status",
            "new_status",
            "changed_by",
            "created_at",
            "updated_at",
            "application_details",
        )
        read_only_fields = fields


class ApplicationRejectSerializer(serializers.Serializer):
    rejection_reason = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )


class BedAssignmentSerializer(serializers.Serializer):
    bed = serializers.IntegerField(min_value=1)
    start_date = serializers.DateField()
    planned_end_date = serializers.DateField()

    def validate(self, attrs):
        if attrs["planned_end_date"] <= attrs["start_date"]:
            raise serializers.ValidationError(
                _("The planned end date must be after the start date.")
            )
        return attrs


class MoveOutSerializer(serializers.Serializer):
    actual_end_date = serializers.DateField()
