from rest_framework import viewsets, status
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.housing.models import Building, Floor, Room, Bed
from apps.housing.serializers import (
    BuildingSerializer,
    FloorSerializer,
    RoomSerializer,
    BedSerializer
)
from apps.residency.models import Residency
from apps.residency.constants import ResidencyStatus
from apps.housing.constants import BedState
from apps.users.models import User

from apps.housing.permissions import IsBuildingCommandant, IsBuildingSecurity


class HousingBaseViewSet(viewsets.ModelViewSet):
    def get_queryset(self):
        queryset = self.queryset
        user = self.request.user


        if user.role == User.Role.COMMANDANT:
            if self.basename == "building":
                return queryset.filter(commandant = user)

            if self.basename == "floor":
                return queryset.filter(building__commandant = user)

            if self.basename == "room":
                return queryset.filter(floor__building__commandant = user)

            if self.basename == "bed":
                return queryset.filter(room__floor__building__commandant = user)

        elif user.role == User.Role.SECURITY:
            if self.basename == "building":
                return queryset.filter(security = user)

            if self.basename == "floor":
                return queryset.filter(building__security = user)

            if self.basename == "room":
                return queryset.filter(floor__building__security = user)

            if self.basename == "bed":
                return queryset.filter(room__floor__building__security = user)

        elif user.role == User.Role.STUDENT:
            return queryset

        return queryset.none()
    
            
    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsBuildingCommandant()]

    def has_residence(self, obj ):
        if self.basename == "floor":
            return Residency.objects.filter(
                bed__room__floor=obj,
            ).exists()

        if self.basename == "room":
            return Residency.objects.filter(
                bed__room=obj,
            ).exists()
        return False


class BuildingViewSet(HousingBaseViewSet):
    queryset = Building.objects.all()
    serializers_class = BuildingSerializer

    def perform_create(self, serializer):
        serializer.save(commandant=self.request.user)

    def destroy(self, request, *args, **kwargs):
        building = self.get_object()

        has_rooms = building.floors.filter(
            rooms__isnull=False
        ).exists()

        has_residencies = Residency.objects.filter(
            bed__room__floor__building=building,
        ).exists()

        if has_rooms or has_residencies:
            building.is_active = False
            building.save(update_fields = ["is_active"])

            return Response(
                {"detail": "Building has associated rooms or residencies. It has been deactivated instead of deleted."},
            )

        building.delete()

class FloorViewSet(HousingBaseViewSet):
    queryset = Floor.objects.select_related("building").all()
    serializers_class = FloorSerializer

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()

        if self.has_residencies(obj):
            return Response(
                {"detail": "Object has associated residencies and cannot be deleted."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        obj.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)

class RoomViewSet(HousingBaseViewSet):
    queryset = Room.objects.select_related("floor__building").all()
    serializers_class = RoomSerializer

    def destroy(self, request, *args, **kwargs):
            obj = self.get_object()
    
            if self.has_residencies(obj):
                return Response(
                    {"detail": "Object has associated residencies and cannot be deleted."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
    
            obj.delete()
    
            return Response(status=status.HTTP_204_NO_CONTENT)


class BedViewSet(HousingBaseViewSet):
    queryset = Bed.objects.select_related("room__floor__building").all()
    serializers_class = BedSerializer

    def destroy(self, request, *args, **kwargs):
        bed = self.get_object()

        active_residency = bed.residencies.filter(
            status=ResidencyStatus.ACTIVE,
        ).exists()

        if active_residency:
            bed.state = BedState.OUT_OF_SERVICE
            bed.save(update_fields=["state"])

            return Response({
                "detail":" Bed is Occupied",
            },
            status=status.HTTP_400_BAD_REQUEST,
            )

        bed.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)