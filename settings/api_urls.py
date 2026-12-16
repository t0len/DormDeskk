from rest_framework.routers import DefaultRouter

from django.urls import include, path

router = DefaultRouter()

urlpatterns = [
    path("users/", include("apps.users.api_urls")),
    path("housing/", include("apps.housing.api_urls")),
    path("residency/", include("apps.residency.api_urls")),
    path("tickets/", include("apps.tickets.api_urls")),
    path("passes/", include("apps.passes.api_urls")),
]
