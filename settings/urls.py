from django.conf import settings
from django.conf.urls import include
from django.urls import path
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "DormDesk"
admin.site.site_title = "DormDesk"
admin.site.index_title = "Общежитие"

urlpatterns = [
    path("admin/", admin.site.urls),
    
    path("", include("apps.users.urls")),
    path("api/v1/", include("settings.api_urls")),

    path("housing/", include("apps.housing.urls")),
    path("residency/", include("apps.residency.urls", namespace="residency")),
    path("tickets/", include("apps.tickets.urls")),
    path("passes/", include("apps.passes.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
