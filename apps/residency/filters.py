from __future__ import annotations

from django.db.models import QuerySet
from rest_framework import serializers
from rest_framework.filters import BaseFilterBackend
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.residency.constants import (
    ApplicationStatus,
    ResidencyStatus,
    RoomTypeChoice,
)


class HousingApplicationFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=ApplicationStatus.values,
        required=False,
    )
    preferred_building = serializers.IntegerField(
        min_value=1,
        required=False,
    )
    preferred_room_type = serializers.ChoiceField(
        choices=RoomTypeChoice.values,
        required=False,
    )
    student = serializers.IntegerField(
        min_value=1,
        required=False,
    )


class ResidencyFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=ResidencyStatus.values,
        required=False,
    )
    student = serializers.IntegerField(
        min_value=1,
        required=False,
    )
    bed = serializers.IntegerField(
        min_value=1,
        required=False,
    )
    building = serializers.IntegerField(
        min_value=1,
        required=False,
        source="bed__room__floor__building_id",
    )


class ApplicationStatusLogFilterSerializer(serializers.Serializer):
    application = serializers.IntegerField(
        min_value=1,
        required=False,
    )
    old_status = serializers.ChoiceField(
        choices=ApplicationStatus.values,
        required=False,
    )
    new_status = serializers.ChoiceField(
        choices=ApplicationStatus.values,
        required=False,
    )


class ResidencyFilterBackend(BaseFilterBackend):
    """Validate and apply residency list filters."""

    def filter_queryset(
        self,
        request: Request,
        queryset: QuerySet,
        view: APIView,
    ) -> QuerySet:
        if getattr(view, "action", None) != "list":
            return queryset

        serializer_class = getattr(
            view,
            "filter_serializer_class",
        )

        serializer = serializer_class(
            data=request.query_params,
        )
        serializer.is_valid(raise_exception=True)

        return queryset.filter(**serializer.validated_data)