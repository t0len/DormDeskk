from rest_framework.routers import SimpleRouter

from apps.passes.api_views import GuestPassViewSet

app_name = "passes_api"

router = SimpleRouter()
router.register("", GuestPassViewSet, basename="guest-pass")

urlpatterns = router.urls
