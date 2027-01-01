from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, viewsets

from apps.common.permissions import IsChief, IsOperatorOrChief
from apps.reports.models import Report

from .models import Team
from .serializers import TeamSerializer

ACTIVE_REPORTS = Count(
    "assignments",
    filter=Q(
        assignments__ended_at__isnull=True,
        assignments__report__status__in=Report.OPEN_STATUSES,
    ),
    distinct=True,
)


@extend_schema_view(
    list=extend_schema(tags=["Teams"], summary="List teams and their workload"),
    retrieve=extend_schema(tags=["Teams"], summary="Get a team"),
    create=extend_schema(tags=["Teams"], summary="Create a team"),
    partial_update=extend_schema(
        tags=["Teams"], summary="Update a team, its leader or its members"
    ),
)
class TeamViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = (
        Team.objects.select_related("leader")
        .prefetch_related("members")
        .annotate(active_reports=ACTIVE_REPORTS)
        .order_by("name")
    )
    serializer_class = TeamSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["is_active"]
    search_fields = ["name"]
    ordering_fields = ["name", "active_reports"]

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [IsChief()]
        return [IsOperatorOrChief()]
