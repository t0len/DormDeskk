from __future__ import annotations

from typing import Any

from django.contrib.auth.mixins import (
    LoginRequiredMixin,
    UserPassesTestMixin,
)
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views.generic import (
    CreateView,
    DetailView,
    ListView,
    UpdateView,
)

from apps.abstracts.rate_limit import rate_limit
from apps.residency.business import cancel_application
from apps.residency.constants import ApplicationStatus
from apps.residency.forms import HousingApplicationForm
from apps.residency.models import HousingApplication, Residency
from apps.residency.services import active_residency_for
from apps.users.models import User


class StudentRequiredMixin(
    LoginRequiredMixin,
    UserPassesTestMixin,
):
    def test_func(self) -> bool:
        user = self.request.user

        return (
            user.is_authenticated
            and user.is_active
            and user.role == User.Role.STUDENT
        )


class HousingApplicationListView(
    StudentRequiredMixin,
    ListView,
):
    model = HousingApplication
    template_name = "residency/application_list.html"
    context_object_name = "applications"

    def get_queryset(self) -> QuerySet[HousingApplication]:
        return HousingApplication.objects.filter(
            student_id=self.request.user.pk,
        ).select_related(
            "preferred_building",
            "reviewed_by",
        )


class HousingApplicationCreateView(
    StudentRequiredMixin,
    CreateView,
):
    model = HousingApplication
    form_class = HousingApplicationForm
    template_name = "residency/application_form.html"
    success_url = reverse_lazy("residency:application_list")

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()

        kwargs["instance"] = HousingApplication(
            student=self.request.user,
            status=ApplicationStatus.PENDING,
        )

        return kwargs

    @rate_limit(scope="user", limit=5, per="minute")
    def post(
        self,
        request: HttpRequest,
        *args: Any,
        **kwargs: Any,
    ) -> HttpResponse:
        return super().post(request, *args, **kwargs)

    def form_valid(
        self,
        form: HousingApplicationForm,
    ) -> HttpResponse:
        try:
            with transaction.atomic():
                User.objects.select_for_update().get(
                    pk=self.request.user.pk,
                )

                return super().form_valid(form)

        except ValidationError as exc:
            form.add_error(None, ValidationError(exc.messages))
            return self.form_invalid(form)


class HousingApplicationCancelView(
    StudentRequiredMixin,
    UpdateView,
):
    model = HousingApplication
    fields = []
    template_name = "residency/application_confirm_cancel.html"
    success_url = reverse_lazy("residency:application_list")

    def get_queryset(self) -> QuerySet[HousingApplication]:
        return HousingApplication.objects.filter(
            student_id=self.request.user.pk,
        )

    def get_object(
        self,
        queryset: QuerySet | None = None,
    ) -> HousingApplication:
        application = super().get_object(queryset)

        if application.status != ApplicationStatus.PENDING:
            raise PermissionDenied(
                _("Only pending applications can be cancelled.")
            )

        return application

    def form_valid(self, form: Any) -> HttpResponse:
        try:
            cancel_application(
                self.object,
                self.request.user,
            )

        except ValidationError as exc:
            form.add_error(None, ValidationError(exc.messages))
            return self.form_invalid(form)

        return redirect(self.success_url)


class ResidencyDetailView(
    StudentRequiredMixin,
    DetailView,
):
    model = Residency
    template_name = "residency/residency_detail.html"
    context_object_name = "residency"

    def get_object(
        self,
        queryset: QuerySet | None = None,
    ) -> Residency | None:
        return active_residency_for(self.request.user)