from collections.abc import Callable
from typing import Any

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.passes import services
from apps.passes.models import GuestPass
from apps.users.models import User
from apps.users.services import is_commandant, is_security

REVIEW_ACTIONS = (
    "approve_passes",
    "reject_passes",
    "expire_overdue_passes",
)

EDITABLE_BY_COMMANDANT = frozenset({"rejection_reason"})
ADMIN_LIST_PER_PAGE = 25
BUILDING_PATH = "residency__bed__room__floor__building"


@admin.register(GuestPass)
class GuestPassAdmin(admin.ModelAdmin):
    list_display = (
        "guest_name",
        "student_email",
        "building_name",
        "pass_type",
        "visit_date",
        "status",
        "reviewed_by",
    )
    list_display_links = ("guest_name",)
    list_filter = (
        "status",
        "pass_type",
        "visit_date",
        (BUILDING_PATH, admin.RelatedOnlyFieldListFilter),
    )
    search_fields = (
        "guest_name",
        "document_number",
        "residency__student__email",
    )
    list_select_related = (
        "residency__student",
        "residency__bed__room__floor__building",
        "reviewed_by",
    )
    date_hierarchy = "visit_date"
    ordering = ("-visit_date", "-pk")
    list_per_page = ADMIN_LIST_PER_PAGE
    show_full_result_count = False
    fieldsets = (
        (
            gettext_lazy("Guest"),
            {"fields": ("residency", "guest_name", "document_number")},
        ),
        (
            gettext_lazy("Visit"),
            {
                "fields": (
                    "pass_type",
                    "visit_date",
                    ("time_from", "time_to"),
                    "student_comment",
                )
            },
        ),
        (
            gettext_lazy("Review"),
            {"fields": ("status", "reviewed_by", "rejection_reason")},
        ),
        (
            gettext_lazy("Dates"),
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    actions = list(REVIEW_ACTIONS)

    def get_queryset(self, request: HttpRequest) -> QuerySet[GuestPass]:
        passes = super().get_queryset(request)
        user = request.user

        if user.is_superuser:
            return passes

        if is_commandant(user):
            return passes.filter(residency__bed__room__floor__building__commandant=user)

        if is_security(user):
            return passes.filter(residency__bed__room__floor__building__security=user)

        return passes.none()

    def get_actions(self, request: HttpRequest) -> dict[str, Any]:
        actions = super().get_actions(request)

        if not _can_review(request.user):
            for name in REVIEW_ACTIONS:
                actions.pop(name, None)

        return actions

    def get_readonly_fields(
        self,
        request: HttpRequest,
        obj: GuestPass | None = None,
    ) -> list[str]:
        return [
            field.name
            for field in GuestPass._meta.fields
            if field.name not in EDITABLE_BY_COMMANDANT
        ]

    @admin.display(
        description=gettext_lazy("student"),
        ordering="residency__student__email",
    )
    def student_email(self, obj: GuestPass) -> str:
        return obj.residency.student.email

    @admin.display(
        description=gettext_lazy("building"),
        ordering=f"{BUILDING_PATH}__name",
    )
    def building_name(self, obj: GuestPass) -> str:
        return obj.get_building().name

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: GuestPass | None = None,
    ) -> bool:
        return _can_review(request.user)

    def has_delete_permission(
        self, request: HttpRequest, obj: GuestPass | None = None
    ) -> bool:
        return False

    @admin.action(description=gettext_lazy("Approve selected passes"))
    def approve_passes(
        self,
        request: HttpRequest,
        queryset: QuerySet[GuestPass],
    ) -> None:
        self._each(
            request,
            queryset,
            lambda guest_pass: services.approve_pass(
                reviewer=request.user,
                guest_pass=guest_pass,
            ),
        )

    @admin.action(
        description=gettext_lazy("Reject selected passes (fill the reason first)")
    )
    def reject_passes(
        self,
        request: HttpRequest,
        queryset: QuerySet[GuestPass],
    ) -> None:
        self._each(
            request,
            queryset,
            lambda guest_pass: services.reject_pass(
                reviewer=request.user,
                guest_pass=guest_pass,
                reason=guest_pass.rejection_reason,
            ),
        )

    @admin.action(description=gettext_lazy("Expire selected overdue passes"))
    def expire_overdue_passes(
        self,
        request: HttpRequest,
        queryset: QuerySet[GuestPass],
    ) -> None:
        expired = services.expire_overdue(queryset=queryset)

        self.message_user(
            request,
            _("Expired passes: %(count)s") % {"count": expired},
            messages.SUCCESS,
        )

    def _each(
        self,
        request: HttpRequest,
        queryset: QuerySet[GuestPass],
        change: Callable[[GuestPass], GuestPass],
    ) -> None:
        done = 0

        for guest_pass in queryset:
            try:
                change(guest_pass)
            except (ValidationError, PermissionDenied) as exc:
                text = "; ".join(getattr(exc, "messages", [str(exc)]))
                self.message_user(
                    request,
                    f"{guest_pass}: {text}",
                    messages.WARNING,
                )
            else:
                done += 1

        self.message_user(
            request,
            _("Done: %(count)s") % {"count": done},
            messages.SUCCESS,
        )


def _can_review(user: User) -> bool:
    return bool(user.is_superuser or is_commandant(user))
