from rest_framework.pagination import PageNumberPagination


class ResidencyPagination(PageNumberPagination):
    """Custom pagination for residency endpoints."""

    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50
