from django_filters import rest_framework as filters

from django.db.models import Q, QuerySet

from apps.passes.constants import PassStatus, PassType
from apps.passes.models import GuestPass

BUILDING_ID_LOOKUP = "residency__bed__room__floor__building_id"


class GuestPassFilter(filters.FilterSet):
    status = filters.ChoiceFilter(choices=PassStatus.choices)
    pass_type = filters.ChoiceFilter(choices=PassType.choices)
    visit_date_from = filters.DateFilter(field_name="visit_date", lookup_expr="gte")
    visit_date_to = filters.DateFilter(field_name="visit_date", lookup_expr="lte")
    building = filters.NumberFilter(field_name=BUILDING_ID_LOOKUP)
    search = filters.CharFilter(method="filter_search")

    class Meta:
        model = GuestPass
        fields = ("status", "pass_type", "visit_date")

    def filter_search(
        self, queryset: QuerySet[GuestPass], name: str, value: str
    ) -> QuerySet[GuestPass]:
        return queryset.filter(
            Q(guest_name__icontains=value)
            | Q(document_number__icontains=value)
            | Q(residency__student__email__icontains=value)
        )
