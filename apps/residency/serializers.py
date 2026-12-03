from rest_framework import serializers

from django.utils.translation import gettext_lazy as _

from apps.residency.constants import ApplicationStatus
from apps.residency.models import (
    ApplicationStatusLog,
    HousingApplication,
    Residency,
)


class HousingApplicationSerializer(serializers.ModelSerializer):
    """Read-only representation of a housing application."""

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
        )
        read_only_fields = fields


class ApplicationStatusLogSerializer(serializers.ModelSerializer):
    """Read-only application status history."""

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
