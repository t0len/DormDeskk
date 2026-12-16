from __future__ import annotations

from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.residency import business
from apps.residency.models import (
    ApplicationStatusLog,
    HousingApplication,
    Residency,
)
from apps.users.models import User


class ResidencyAdminBase(admin.ModelAdmin):
    building_lookup: str = ""
    list_per_page = 20

    def has_process_permission(self, request: HttpRequest) -> bool:
        return (
            request.user.is_active
            and request.user.is_staff
            and request.user.role == User.Role.COMMANDANT
        )

    def has_module_permission(self, request: HttpRequest) -> bool:
        return self.has_view_permission(request)

    def has_view_permission(
        self,
        request: HttpRequest,
        obj: models.Model | None = None,
    ) -> bool:
        user = request.user

        if not user.is_active or not user.is_staff:
            return False

        if user.is_superuser:
            return True

        if not self.has_process_permission(request):
            return False

        if obj is None:
            return True

        return self.get_queryset(request).filter(pk=obj.pk).exists()

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: models.Model | None = None,
    ) -> bool:
        return False

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: models.Model | None = None,
    ) -> bool:
        return False

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        queryset = super().get_queryset(request)

        if request.user.is_active and request.user.is_superuser:
            return queryset

        if self.has_process_permission(request):
            return queryset.filter(
                **{self.building_lookup: request.user.pk}
            )

        return queryset.none()


class ApplicationStatusLogInline(admin.TabularInline):
    model = ApplicationStatusLog
    extra = 0
    readonly_fields = (
        "old_status",
        "new_status",
        "changed_by",
        "created_at",
    )
    can_delete = False

    def has_add_permission(self, request, obj=None) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(HousingApplication)
class HousingApplicationAdmin(ResidencyAdminBase):
    building_lookup = "preferred_building__commandant_id"

    list_display = (
        "id",
        "student",
        "preferred_building",
        "preferred_room_type",
        "status",
        "created_at",
    )
    list_filter = (
        "status",
        "preferred_room_type",
        ("preferred_building", admin.RelatedOnlyFieldListFilter),
    )
    search_fields = (
        "student__email",
        "student__first_name",
        "student__last_name",
        "comment",
    )
    list_select_related = (
        "student",
        "preferred_building",
        "reviewed_by",
    )
    readonly_fields = (
        "student",
        "preferred_building",
        "preferred_room_type",
        "comment",
        "status",
        "reviewed_by",
        "reviewed_at",
        "rejection_reason",
        "created_at",
        "updated_at",
    )
    ordering = ("-created_at",)
    inlines = [ApplicationStatusLogInline]
    actions = ["make_approved", "make_rejected"]

    @admin.action(
        permissions=["process"],
        description=_("Approve selected applications"),
    )
    def make_approved(
        self,
        request: HttpRequest,
        queryset: QuerySet[HousingApplication],
    ) -> None:
        updated = 0

        for application in queryset:
            try:
                business.approve_application(application, request.user)
                updated += 1
            except ValidationError as exc:
                self.message_user(
                    request,
                    "; ".join(exc.messages),
                    messages.WARNING,
                )

        self.message_user(
            request,
            _("Approved applications: %(count)s") % {"count": updated},
            messages.SUCCESS,
        )

    @admin.action(
        permissions=["process"],
        description=_("Reject selected applications"),
    )
    def make_rejected(
        self,
        request: HttpRequest,
        queryset: QuerySet[HousingApplication],
    ) -> None:
        updated = 0

        for application in queryset:
            try:
                business.reject_application(
                    application,
                    request.user,
                    str(_("Rejected by the commandant through the admin panel.")),
                )
                updated += 1
            except ValidationError as exc:
                self.message_user(
                    request,
                    "; ".join(exc.messages),
                    messages.WARNING,
                )

        self.message_user(
            request,
            _("Rejected applications: %(count)s") % {"count": updated},
            messages.SUCCESS,
        )


@admin.register(Residency)
class ResidencyAdmin(ResidencyAdminBase):
    building_lookup = "bed__room__floor__building__commandant_id"

    list_display = (
        "id",
        "student",
        "bed",
        "status",
        "start_date",
        "planned_end_date",
        "actual_end_date",
    )
    list_filter = (
        "status",
        "start_date",
        "planned_end_date",
        ("bed__room__floor__building", admin.RelatedOnlyFieldListFilter),
    )
    search_fields = (
        "student__email",
        "student__first_name",
        "student__last_name",
        "bed__room__number",
    )
    list_select_related = (
        "student",
        "bed",
        "bed__room",
        "bed__room__floor",
        "bed__room__floor__building",
    )
    readonly_fields = (
        "student",
        "bed",
        "application",
        "status",
        "start_date",
        "planned_end_date",
        "actual_end_date",
        "created_at",
        "updated_at",
    )
    ordering = ("-start_date",)
    actions = ["evict_residents"]

    @admin.action(
        permissions=["process"],
        description=_("Move out selected students"),
    )
    def evict_residents(
        self,
        request: HttpRequest,
        queryset: QuerySet[Residency],
    ) -> None:
        updated = 0

        for residency in queryset:
            try:
                business.move_out(
                    residency,
                    request.user,
                    timezone.localdate(),
                )
                updated += 1
            except ValidationError as exc:
                self.message_user(
                    request,
                    "; ".join(exc.messages),
                    messages.WARNING,
                )

        self.message_user(
            request,
            _("Students moved out: %(count)s") % {"count": updated},
            messages.SUCCESS,
        )


@admin.register(ApplicationStatusLog)
class ApplicationStatusLogAdmin(ResidencyAdminBase):
    building_lookup = (
        "application__preferred_building__commandant_id"
    )

    list_display = (
        "application",
        "old_status",
        "new_status",
        "changed_by",
        "created_at",
    )
    list_filter = ("old_status", "new_status", "created_at")
    search_fields = (
        "application__student__email",
        "changed_by__email",
    )
    list_select_related = (
        "application",
        "application__student",
        "changed_by",
    )
    readonly_fields = (
        "application",
        "old_status",
        "new_status",
        "changed_by",
        "created_at",
        "updated_at",
    )
    ordering = ("-created_at",)
    actions = None