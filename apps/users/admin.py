from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from apps.users.forms import AdminUserChangeForm, AdminUserCreationForm
from apps.users.models import StudentProfile, User


class StudentProfileInline(admin.StackedInline):
    model = StudentProfile
    extra = 0
    max_num = 1
    readonly_fields = ("created_at", "updated_at")


@admin.action(description=_("Deactivate selected users"))
def deactivate_users(
    modeladmin: admin.ModelAdmin,
    request: HttpRequest,
    queryset: QuerySet[User],
) -> None:
    updated = (
        queryset.exclude(pk=request.user.pk)
        .filter(is_active=True)
        .update(is_active=False)
    )
    modeladmin.message_user(
        request,
        ngettext(
            "%(count)d user was deactivated.",
            "%(count)d users were deactivated.",
            updated,
        )
        % {"count": updated},
        messages.SUCCESS,
    )


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = AdminUserChangeForm
    add_form = AdminUserCreationForm
    inlines = (StudentProfileInline,)
    list_display = (
        "email",
        "last_name",
        "first_name",
        "role",
        "phone",
        "is_staff",
        "is_active",
    )
    list_display_links = ("email",)
    list_filter = ("role", "is_active", "is_staff", "preferred_language")
    list_select_related = ("student_profile",)
    search_fields = (
        "email",
        "first_name",
        "last_name",
        "student_profile__student_number",
    )
    ordering = ("email",)
    date_hierarchy = "created_at"
    list_per_page = 50
    filter_horizontal = ("groups", "user_permissions")
    readonly_fields = ("created_at", "updated_at", "last_login")
    actions = (deactivate_users,)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            _("Personal info"),
            {
                "fields": (
                    "first_name",
                    "last_name",
                    "phone",
                    "role",
                    "preferred_language",
                )
            },
        ),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (_("Dates"), {"fields": ("last_login", "created_at", "updated_at")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "last_name",
                    "phone",
                    "role",
                    "password1",
                    "password2",
                ),
            },
        ),
    )


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ("student_number", "user", "faculty", "group", "course")
    list_filter = ("faculty", "course")
    list_select_related = ("user",)
    search_fields = (
        "student_number",
        "user__email",
        "user__first_name",
        "user__last_name",
        "group",
    )
    autocomplete_fields = ("user",)
    ordering = ("student_number",)
    list_per_page = 50
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("user", "student_number")}),
        (_("Study"), {"fields": ("faculty", "group", "course")}),
        (_("Dates"), {"fields": ("created_at", "updated_at")}),
    )
