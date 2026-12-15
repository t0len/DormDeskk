from rest_framework.routers import DefaultRouter

from apps.housing.api_views import (
    BedViewSet,
    BuildingViewSet,
    FloorViewSet,
    RoomViewSet,
)

router = DefaultRouter()

router.register("buildings", BuildingViewSet, basename="building")
router.register("floors", FloorViewSet, basename="floor")
router.register("rooms", RoomViewSet, basename="room")
router.register("beds", BedViewSet, basename="bed")

urlpatterns = router.urls
