from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError

from django.db.models import Q, QuerySet
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from django.utils import timezone

from apps.abstracts.rate_limit import rate_limit
from apps.housing.constants import BedState
from apps.housing.models import Bed, Building, Floor, Room
from apps.housing.permissions import IsBuildingCommandant, IsBuildingSecurity
from apps.housing.serializers import (
    AvailableBedsSerializer,
    BedReadSerializer,
    BedWriteSerializer,
    BuildingOccupancySerializer,
    BuildingReadSerializer,
    BuildingWriteSerializer,
    FloorReadSerializer,
    FloorWriteSerializer,
    RoomReadSerializer,
    RoomWriteSerializer,
)
from apps.housing.tasks import (
    notify_commandant_bed_out_of_service,
    rebuild_building_occupancy,
)
from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency
from apps.users.models import User


class HousingBaseViewSet(viewsets.ModelViewSet):
    def get_queryset(self) -> QuerySet:
        queryset = self.queryset.all().order_by("pk")
        user = self.request.user

        if not user.is_authenticated:
            return queryset.none()

        if user.role == User.Role.COMMANDANT:
            if self.basename == "building":
                return queryset.filter(commandant=user)

            if self.basename == "floor":
                return queryset.filter(building__commandant=user)

            if self.basename == "room":
                return queryset.filter(floor__building__commandant=user)

            if self.basename == "bed":
                return queryset.filter(room__floor__building__commandant=user)

        elif user.role == User.Role.SECURITY:
            if self.basename == "building":
                return queryset.filter(security=user)

            if self.basename == "floor":
                return queryset.filter(building__security=user)

            if self.basename == "room":
                return queryset.filter(floor__building__security=user)

            if self.basename == "bed":
                return queryset.filter(room__floor__building__security=user)

        elif user.role == User.Role.STUDENT:
            return queryset

        return queryset.none()

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            if (
                self.request.user.is_authenticated
                and self.request.user.role == User.Role.SECURITY
            ):
                return [IsAuthenticated(), IsBuildingSecurity()]

            return [IsAuthenticated()]

        return [IsAuthenticated(), IsBuildingCommandant()]


    def has_residence(self, obj) -> bool:
        residencies = Residency.objects.all()

        if isinstance(obj, Building):
            return residencies.filter(
                bed__room__floor__building=obj,
            ).exists()

        if isinstance(obj, Floor):
            return residencies.filter(
                bed__room__floor=obj,
            ).exists()

        if isinstance(obj, Room):
            return residencies.filter(
                bed__room=obj,
            ).exists()

        if isinstance(obj, Bed):
            return residencies.filter(bed=obj).exists()

        return False


class BuildingViewSet(HousingBaseViewSet):
    queryset = Building.objects.prefetch_related(
        "floors__room",
    )

    def get_queryset(self) -> QuerySet:
        queryset = super().get_queryset()

        is_active = self.request.query_params.get("is_active")

        if is_active is not None:
            value = is_active.lower()

            if value not in ("true", "false"):
                raise ValidationError({
                    "is_active": "Use 'true' or 'false'."
                })

            queryset = queryset.filter(is_active=(value == "true"))

        return queryset
    
    serializer_class = BuildingWriteSerializer

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return BuildingReadSerializer

        return BuildingWriteSerializer

    def perform_create(self, serializer):
        serializer.save(commandant=self.request.user)


    def destroy(self, request, *args, **kwargs):
        building = self.get_object()

        has_rooms = building.floors.filter(room__isnull=False).exists()
        has_residencies = self.has_residence(building)

        if has_rooms or has_residencies:
            building.is_active = False
            building.save(update_fields=["is_active", "updated_at"])

            return Response(
                {
                    "detail": _(
                        "Building has associated rooms or residencies. "
                        "It has been deactivated instead of deleted."
                    )
                },
                status=status.HTTP_200_OK,
            )

        building.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


    @action(detail=True, methods=["get"], url_path="occupancy")
    def occupancy(self, request, pk=None):
        building = self.get_object()

        total_beds = Bed.objects.filter(
            room__floor__building=building,
        ).count()

        out_of_service_beds = Bed.objects.filter(
            room__floor__building=building,
            state=BedState.OUT_OF_SERVICE,
        ).count()

        today = timezone.localdate()

        occupied_beds_ids = (
            Residency.objects.filter(
                status=ResidencyStatus.ACTIVE,
                bed__room__floor__building=building,
                start_date__lte=today,
            )
            .filter(
                Q(
                    actual_end_date__isnull=True,
                    planned_end_date__gte=today,
                )
                | Q(actual_end_date__gte=today)
            )
            .values_list("bed_id", flat=True)
            .distinct()
        )

        occupied_beds = Bed.objects.filter(
            id__in=occupied_beds_ids, state=BedState.NORMAL
        ).count()

        free_beds = (
            Bed.objects.filter(room__floor__building=building, state=BedState.NORMAL)
            .exclude(id__in=occupied_beds_ids)
            .count()
        )

        data = {
            "building_id": building.id,
            "building_name": building.name,
            "total_beds": total_beds,
            "occupied_beds": occupied_beds,
            "free_beds": free_beds,
            "out_of_service_beds": out_of_service_beds,
        }

        serializer = BuildingOccupancySerializer(data)
        return Response(serializer.data)


class FloorViewSet(HousingBaseViewSet):
    queryset = Floor.objects.select_related(
        "building",
    ).prefetch_related(
        "room",
    )

    def get_queryset(self) -> QuerySet:
        queryset = super().get_queryset()

        building_id = self.request.query_params.get("building")

        if building_id is not None:
            try:
                building_id = int(building_id)
            except (TypeError, ValueError):
                raise ValidationError({
                    "building": _("Enter a valid building ID.")
                })

            if building_id < 1:
                raise ValidationError({
                    "building": _("Building ID must be greater than zero.")
                })

            queryset = queryset.filter(building_id=building_id)

        return queryset

    serializer_class = FloorWriteSerializer

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return FloorReadSerializer

        return FloorWriteSerializer

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()

        if self.has_residence(obj):
            return Response(
                {
                    "detail": _(
                        "Object has associated residencies and cannot be deleted."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        obj.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


class RoomViewSet(HousingBaseViewSet):
    queryset = Room.objects.select_related(
        "floor__building",
    ).prefetch_related(
        "beds",
    )

    def get_queryset(self) -> QuerySet:
        queryset = super().get_queryset()

        floor_id = self.request.query_params.get("floor")
        room_type = self.request.query_params.get("room_type")
        gender = self.request.query_params.get("gender")

        if floor_id is not None:
            try:
                floor_id = int(floor_id)
            except (TypeError, ValueError):
                raise ValidationError({
                    "floor": _("Enter a valid floor ID.")
                })

            if floor_id < 1:
                raise ValidationError({
                    "floor": _("Floor ID must be greater than zero.")
                })

            queryset = queryset.filter(floor_id=floor_id)

        if room_type is not None:
            valid_room_types = [choice[0] for choice in Room._meta.get_field("room_type").choices]

            if room_type not in valid_room_types:
                raise ValidationError({
                    "room_type": _("Select a valid room type.")
                })

            queryset = queryset.filter(room_type=room_type)

        if gender is not None:
            valid_genders = [choice[0] for choice in Room._meta.get_field("gender").choices]

            if gender not in valid_genders:
                raise ValidationError({
                    "gender": _("Select a valid gender.")
                })

            queryset = queryset.filter(gender=gender)

        return queryset

    serializer_class = RoomWriteSerializer

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return RoomReadSerializer

        return RoomWriteSerializer

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()

        if self.has_residence(obj):
            return Response(
                {
                    "detail": _(
                        "Object has associated residencies and cannot be deleted."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        obj.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


class BedViewSet(HousingBaseViewSet):
    queryset = Bed.objects.select_related("room__floor__building").all()

    def get_queryset(self) -> QuerySet:
        queryset = super().get_queryset()

        room_id = self.request.query_params.get("room")
        building_id = self.request.query_params.get("building")
        state = self.request.query_params.get("state")

        if room_id is not None:
            try:
                room_id = int(room_id)
            except (TypeError, ValueError):
                raise ValidationError({
                    "room": _("Enter a valid room ID.")
                })

            if room_id < 1:
                raise ValidationError({
                    "room": _("Room ID must be greater than zero.")
                })

            queryset = queryset.filter(room_id=room_id)

        if building_id is not None:
            try:
                building_id = int(building_id)
            except (TypeError, ValueError):
                raise ValidationError({
                    "building": _("Enter a valid building ID.")
                })

            if building_id < 1:
                raise ValidationError({
                    "building": _("Building ID must be greater than zero.")
                })

            queryset = queryset.filter(
                room__floor__building_id=building_id
            )

        if state is not None:
            valid_states = [
                choice[0]
                for choice in Bed._meta.get_field("state").choices
            ]

            if state not in valid_states:
                raise ValidationError({
                    "state": _("Select a valid bed state.")
                })

            queryset = queryset.filter(state=state)

        return queryset

    serializer_class = BedWriteSerializer

    def get_serializer_class(self):
        if self.action in ("list", "retrieve", "available_beds"):
            return BedReadSerializer

        return BedWriteSerializer

    def update_occupancy_cache(self, bed):
        building_id = bed.room.floor.building_id

        transaction.on_commit(
            lambda: rebuild_building_occupancy.delay(building_id)
        )

    def perform_create(self, serializer):
        bed = serializer.save()
        self.update_occupancy_cache(bed)

    def perform_update(self, serializer):
        bed = serializer.save()
        self.update_occupancy_cache(bed)

    
    def destroy(self, request, *args, **kwargs):
        bed = self.get_object()

        residencies = bed.residencies.all()
        active_residency = residencies.filter(
            status=ResidencyStatus.ACTIVE
        ).exists()

        if active_residency:
            bed.state = BedState.OUT_OF_SERVICE
            bed.save(update_fields=["state", "updated_at"])

            transaction.on_commit(
                lambda: rebuild_building_occupancy.delay(
                    bed.room.floor.building_id
                )
            )
            transaction.on_commit(
                lambda: notify_commandant_bed_out_of_service.delay(bed.id)
            )

            return Response(
                {
                    "detail": _(
                        "The occupied bed was marked as out of service."
                    ),
                    "state": bed.state,
                },
                status=status.HTTP_200_OK,
            )

        if residencies.exists():
            return Response(
                {
                    "detail": _(
                        "The bed cannot be deleted because it has residency history."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        building_id = bed.room.floor.building_id
        bed.delete()

        transaction.on_commit(
            lambda: rebuild_building_occupancy.delay(building_id)
        )

        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"], url_path="available")
    @rate_limit(scope="ip", limit=10, per="minute")
    def available_beds(self, request):
        filters = AvailableBedsSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)

        data = filters.validated_data
        selected_date = data["date"]

        beds = self.get_queryset().filter(state=BedState.NORMAL)

        if "building" in data:
            beds = beds.filter(room__floor__building_id=data["building"])

        if "room_type" in data:
            beds = beds.filter(room__room_type=data["room_type"])

        if "gender" in data:
            beds = beds.filter(room__gender=data["gender"])

        occupied_bed_ids = (
            Residency.objects.filter(
                status=ResidencyStatus.ACTIVE,
                start_date__lte=selected_date,
            )
            .filter(
                Q(actual_end_date__isnull=True, planned_end_date__gte=selected_date)
                | Q(actual_end_date__gte=selected_date)
            )
            .values_list("bed_id", flat=True)
        )

        beds = beds.exclude(id__in=occupied_bed_ids).distinct()

        page = self.paginate_queryset(beds)

        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(beds, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path="take-out-of-service")
    def take_out_of_service(self, request, pk=None):
        bed = self.get_object()
        bed.state = BedState.OUT_OF_SERVICE
        bed.save()

        building_id = bed.room.floor.building_id

        transaction.on_commit(
            lambda: rebuild_building_occupancy.delay(building_id)
        )

        active_residency = bed.residencies.filter(
            status=ResidencyStatus.ACTIVE
        ).exists()

        if active_residency:
            transaction.on_commit(
                lambda: notify_commandant_bed_out_of_service.delay(bed.id)
            )

        return Response(
            {
                "success": True,
                "message": _("Bed has been taken out of service."),
                "has_active_residency": active_residency,
            }
        )

    @action(detail=True, methods=["post"], url_path="restore")
    def restore(self, request, pk=None):
        bed = self.get_object()
        bed.state = BedState.NORMAL
        bed.save()

        building_id = bed.room.floor.building_id

        transaction.on_commit(
            lambda: rebuild_building_occupancy.delay(building_id)
        )

        return Response(
            {
                "success": True,
                "message": _("Bed has been restored."),
            }
        )
