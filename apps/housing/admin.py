from django.contrib import admin
from django.db import transaction

from apps.housing.constants import BedState
from apps.housing.models import Bed, Building, Floor, Room
from apps.housing.tasks import (
    notify_commandant_bed_out_of_service,
    rebuild_building_occupancy,
)
from apps.residency.constants import ResidencyStatus


class FloorInline(admin.TabularInline):
    model = Floor
    extra = 1


class RoomInline(admin.TabularInline):
    model = Room
    extra = 1


class BedInline(admin.TabularInline):
    model = Bed
    extra = 1


@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):
    list_select_related = ("commandant",)
    list_display = ("name", "address", "is_active", "commandant")
    list_filter = ("is_active",)
    search_fields = ("name", "address")
    inlines = [FloorInline]
    filter_horizontal = ("security",)


@admin.register(Floor)
class FloorAdmin(admin.ModelAdmin):
    list_select_related = ("building",)
    list_display = ("building", "number")
    list_filter = ("building",)
    search_fields = ("building__name", "number")
    inlines = [RoomInline]


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_select_related = ("floor", "floor__building")
    list_display = ("number", "floor", "room_type", "gender")
    list_filter = ("floor__building", "room_type", "gender")
    search_fields = ("number", "floor__building__name")
    inlines = [BedInline]


@admin.register(Bed)
class BedAdmin(admin.ModelAdmin):
    list_select_related = ("room", "room__floor", "room__floor__building")
    list_display = ("room", "number", "state")
    list_filter = ("state", "room__room_type", "room__floor__building")
    search_fields = ("room__number", "room__floor__building__name")
    actions = ["make_out_of_service", "make_normal"]

    @admin.action(description="Снять места с эксплуатации")
    def make_out_of_service(self, request, queryset):
        building_ids = set(queryset.values_list("room__floor__building_id", flat=True))

        occupied_bed_ids = list(
            queryset.filter(residencies__status=ResidencyStatus.ACTIVE)
            .values_list("id", flat=True)
            .distinct()
        )

        updated = queryset.update(state=BedState.OUT_OF_SERVICE)

        def run_tasks():
            for building_id in building_ids:
                rebuild_building_occupancy.delay(building_id)

            for bed_id in occupied_bed_ids:
                notify_commandant_bed_out_of_service.delay(bed_id)

        transaction.on_commit(run_tasks, robust=True)

        self.message_user(request, f"Снято с эксплуатации мест: {updated}")

    @admin.action(description="Вернуть выбранные в строй")
    def make_normal(self, request, queryset):
        building_ids = set(queryset.values_list("room__floor__building_id", flat=True))

        updated = queryset.update(state=BedState.NORMAL)

        def run_tasks():
            for building_id in building_ids:
                rebuild_building_occupancy.delay(building_id)

        transaction.on_commit(run_tasks, robust=True)

        self.message_user(request, f"Возвращено в строй: {updated}")
