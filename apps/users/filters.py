from django_filters import rest_framework as filters

from django.db.models import Q, QuerySet

from apps.users.models import StudentProfile, User


class UserFilter(filters.FilterSet):
    search = filters.CharFilter(method="filter_search")
    has_profile = filters.BooleanFilter(
        field_name="student_profile", lookup_expr="isnull", exclude=True
    )

    class Meta:
        model = User
        fields = ("role", "is_active", "preferred_language")

    def filter_search(
        self, queryset: QuerySet[User], name: str, value: str
    ) -> QuerySet[User]:
        return queryset.filter(
            Q(email__icontains=value)
            | Q(first_name__icontains=value)
            | Q(last_name__icontains=value)
        )


class StudentProfileFilter(filters.FilterSet):
    faculty = filters.CharFilter(lookup_expr="icontains")
    course_min = filters.NumberFilter(field_name="course", lookup_expr="gte")
    course_max = filters.NumberFilter(field_name="course", lookup_expr="lte")

    class Meta:
        model = StudentProfile
        fields = ("group", "course")
