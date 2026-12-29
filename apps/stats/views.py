from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import IsOperatorOrChief

from . import selectors
from .serializers import (
    HotspotQuerySerializer,
    HotspotSerializer,
    OverviewSerializer,
    PeriodSerializer,
    TrendSerializer,
)


class StatsView(APIView):
    permission_classes = [IsOperatorOrChief]
    query_serializer = PeriodSerializer

    def get_params(self):
        query = self.query_serializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return query.validated_data


class OverviewView(StatsView):
    @extend_schema(
        tags=["Statistics"],
        summary="Get the main indicators",
        parameters=[PeriodSerializer],
        responses=OverviewSerializer,
    )
    def get(self, request):
        return Response(OverviewSerializer(selectors.overview(**self.get_params())).data)


class TrendsView(StatsView):
    @extend_schema(
        tags=["Statistics"],
        summary="Get daily created and resolved reports",
        description="Covers the last 30 days by default and 366 days at most.",
        parameters=[PeriodSerializer],
        responses=TrendSerializer(many=True),
    )
    def get(self, request):
        return Response(TrendSerializer(selectors.trends(**self.get_params()), many=True).data)


class HotspotsView(StatsView):
    query_serializer = HotspotQuerySerializer

    @extend_schema(
        tags=["Statistics"],
        summary="Get the areas with the most reports",
        parameters=[HotspotQuerySerializer],
        responses=HotspotSerializer(many=True),
    )
    def get(self, request):
        cells = selectors.hotspots(**self.get_params())
        return Response(HotspotSerializer(cells, many=True).data)
