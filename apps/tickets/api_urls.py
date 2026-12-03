from django.urls import path

from apps.tickets import api_views

app_name = "tickets_api"

urlpatterns = [
    path("", api_views.TicketListCreateView.as_view(), name="list"),
    path("<int:ticket_id>/", api_views.TicketDetailView.as_view(), name="detail"),
    path(
        "<int:ticket_id>/comments/",
        api_views.TicketCommentListCreateView.as_view(),
        name="comments",
    ),
    path(
        "<int:ticket_id>/comments/<int:comment_id>/",
        api_views.TicketCommentDetailView.as_view(),
        name="comment",
    ),
    path(
        "<int:ticket_id>/comments/<int:comment_id>",
        api_views.TicketCommentDetailView.as_view(),
    ),
    path(
        "<int:ticket_id>/change-status/",
        api_views.TicketStatusView.as_view(),
        name="change-status",
    ),
    path(
        "<int:ticket_id>/assign/",
        api_views.TicketAssignmentView.as_view(),
        name="assign",
    ),
]
