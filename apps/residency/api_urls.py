from rest_framework.routers import DefaultRouter

from rest_framework.permissions import IsAuthenticated

from apps.residency.permissions import IsResidencyOwner
from django.urls import path

from apps.residency.api_views import (
    ApplicationStatusLogViewSet,
    HousingApplicationViewSet,
    ResidencyViewSet,
)

app_name = "residency_api"

router = DefaultRouter()

router.register(
    "applications",
    HousingApplicationViewSet,
    basename="application",
)

router.register(
    "residencies",
    ResidencyViewSet,
    basename="residency",
)

router.register(
    "status-logs",
    ApplicationStatusLogViewSet,
    basename="status-log",
)

urlpatterns = [
    path(
        "my-room/",
        ResidencyViewSet.as_view(
            {"get": "my_room"},
            permission_classes=[
                IsAuthenticated,
                IsResidencyOwner,
            ],
        ),
        name="my-room",
    ),
    *router.urls,
]
