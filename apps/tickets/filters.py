from django_filters import rest_framework as filters

from apps.tickets.constants import TicketCategory, TicketPriority, TicketStatus
from apps.tickets.models import Ticket


class TicketFilter(filters.FilterSet):
    status = filters.ChoiceFilter(choices=TicketStatus.choices)
    category = filters.ChoiceFilter(choices=TicketCategory.choices)
    priority = filters.ChoiceFilter(choices=TicketPriority.choices)

    class Meta:
        model = Ticket
        fields = ("status", "category", "priority")
