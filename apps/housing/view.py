from typing import Any

from django.db.models import QuerySet
from django.utils import timezone
from django.views.generic import DetailView, ListView
from django.db.models import Exists, OuterRef, Q, Prefetch

from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency
from apps.housing.models import Building, Room, Floor
from apps.residency.services import bed_is_occupied


class BuildingListView(ListView):
    model = Building
    template_name = "housing/building_list.html"
    context_object_name = "buildings"

    def get_queryset(self) -> QuerySet[Building]:
        return Building.objects.filter(is_active=True)


class BuildingDetailView(DetailView):
    model = Building
    template_name = "housing/building_detail.html"
    context_object_name = "building"

    def get_queryset(self) -> QuerySet[Building]:
        return Building.objects.prefetch_related(
            Prefetch(
                "floors",
                queryset=Floor.objects.prefetch_related(
                    "room",
                    "room__beds",
                ),
            )
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        building = self.object

        context["floors"] = building.floors.all()

        return context


class RoomDetailView(DetailView):
    model = Room
    template_name = "housing/room_detail.html"
    context_object_name = "room"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        room = self.object
        today = timezone.localdate()

        active_residencies = Residency.objects.filter(
            bed_id=OuterRef("pk"),
            status=ResidencyStatus.ACTIVE,
            start_date__lte=today,
        ).filter(
            Q(
                actual_end_date__isnull=True,
                planned_end_date__gte=today,
            ) | Q(actual_end_date__gte=today)
        )

        beds = room.beds.annotate(
            is_occupied=Exists(active_residencies)
        )

        context["beds_with_status"] = [
            {
                "bed": bed,
                "is_occupied": bed.is_occupied,
            }
            for bed in beds
        ]

        return context