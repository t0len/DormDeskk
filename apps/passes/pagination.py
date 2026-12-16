from rest_framework.pagination import PageNumberPagination

from apps.passes.constants import (
    PAGE_SIZE_QUERY_PARAM,
    PASSES_MAX_PAGE_SIZE,
    PASSES_PAGE_SIZE,
)


class GuestPassPagination(PageNumberPagination):
    page_size = PASSES_PAGE_SIZE
    page_size_query_param = PAGE_SIZE_QUERY_PARAM
    max_page_size = PASSES_MAX_PAGE_SIZE
