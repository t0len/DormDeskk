from rest_framework.pagination import PageNumberPagination

from apps.users.constants import USERS_PAGE_SIZE


class UserPagination(PageNumberPagination):

    page_size = USERS_PAGE_SIZE