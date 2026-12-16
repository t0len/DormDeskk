from rest_framework.pagination import PageNumberPagination

from apps.users.constants import (
    PAGE_SIZE_QUERY_PARAM,
    USERS_MAX_PAGE_SIZE,
    USERS_PAGE_SIZE,
)


class UserPagination(PageNumberPagination):
    page_size = USERS_PAGE_SIZE
    page_size_query_param = PAGE_SIZE_QUERY_PARAM
    max_page_size = USERS_MAX_PAGE_SIZE
