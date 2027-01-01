from django.db.models import Exists, OuterRef
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.common.permissions import IsChief, IsFieldStaff, IsOperatorOrChief
from apps.common.serializers import DetailSerializer
from apps.operations import services as operations

from . import services
from .filters import ReportFilter
from .models import Category, Confirmation, Report
from .serializers import (
    AssignSerializer,
    CategorySerializer,
    ConfirmationResultSerializer,
    MergeSerializer,
    NearbyQuerySerializer,
    NearbyReportSerializer,
    NoteSerializer,
    ReasonSerializer,
    ReportCreateSerializer,
    ReportDetailSerializer,
    ReportFeatureSerializer,
    ReportSerializer,
    ResolveSerializer,
)

MAP_LIMIT = 2000
NEARBY_LIMIT = 50

CONFLICT = OpenApiResponse(DetailSerializer, description="Not possible in the current state")


def workflow_schema(summary, description="", request=NoteSerializer):
    return extend_schema(
        tags=["Workflow"],
        summary=summary,
        description=description,
        request=request,
        responses={200: ReportDetailSerializer, 409: CONFLICT},
    )


@extend_schema_view(
    list=extend_schema(tags=["Categories"], summary="List report categories"),
    retrieve=extend_schema(tags=["Categories"], summary="Get a category"),
    create=extend_schema(tags=["Categories"], summary="Create a category"),
    partial_update=extend_schema(tags=["Categories"], summary="Update or disable a category"),
)
class CategoryViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    lookup_field = "code"
    http_method_names = ["get", "post", "patch", "head", "options"]
    pagination_class = None
    filterset_fields = ["group"]
    search_fields = ["code", "name_fr", "name_ar", "name_en"]
    ordering_fields = ["group", "severity"]

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [IsChief()]
        return [IsAuthenticated()]

    def get_queryset(self):
        categories = super().get_queryset()
        if getattr(self, "swagger_fake_view", False) or self.request.user.supervises:
            return categories
        return categories.filter(is_active=True)


@extend_schema_view(
    list=extend_schema(
        tags=["Reports"],
        summary="List reports",
        description=(
            "Citizens see their own reports, agents and team leaders also see the reports "
            "assigned to them, operators and chiefs see everything. With `assigned_to_me=true`, "
            "add `is_open=true` for the current work or `is_open=false` for the past work."
        ),
    ),
    retrieve=extend_schema(tags=["Reports"], summary="Get a report with its photos and timeline"),
)
class ReportViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Report.objects.all()
    filterset_class = ReportFilter
    search_fields = ["reference", "description", "address"]
    ordering_fields = ["created_at", "priority_score", "due_at", "confirmation_count"]

    supervisor_actions = {
        "map",
        "verify",
        "reject",
        "assign",
        "send_back",
        "close",
        "merge",
        "split",
    }
    field_actions = {"start", "resolve"}

    def get_permissions(self):
        if self.action in self.supervisor_actions:
            return [IsOperatorOrChief()]
        if self.action in self.field_actions:
            return [IsFieldStaff()]
        return [IsAuthenticated()]

    def get_throttles(self):
        self.throttle_scope = "report" if self.action == "create" else None
        return super().get_throttles()

    def get_serializer_class(self):
        if self.action == "list":
            return ReportSerializer
        return ReportDetailSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Report.objects.none()
        if self.action in ("confirm", "withdraw_confirmation"):
            return Report.objects.all()
        reports = (
            Report.objects.visible_to(self.request.user)
            .select_related("category")
            .prefetch_related("photos")
        )
        if self.action == "list":
            return reports
        return reports.select_related("reporter", "duplicate_of").prefetch_related(
            "events__actor",
            "assignments__team",
            "assignments__assignee",
            "duplicate_of__photos",
            "duplicate_of__events__actor",
            "duplicate_of__assignments__team",
            "duplicate_of__assignments__assignee",
        )

    def filter_queryset(self, queryset):
        if self.action in ("list", "map"):
            return super().filter_queryset(queryset)
        return queryset

    def respond(self, report, status_code=status.HTTP_200_OK):
        fresh = ReportViewSet.queryset.select_related("category", "reporter", "duplicate_of").get(
            pk=report.pk
        )
        serializer = ReportDetailSerializer(fresh, context=self.get_serializer_context())
        return Response(serializer.data, status=status_code)

    def validated(self, serializer_class):
        serializer = serializer_class(data=self.request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    @extend_schema(
        tags=["Reports"],
        summary="Submit a report",
        description=(
            "If an open report of the same category exists nearby, the new report is grouped "
            "with it and `duplicate_of` holds the main report. Sending the same `client_ref` "
            "twice returns the first report with status 200."
        ),
        request={
            "multipart/form-data": ReportCreateSerializer,
            "application/json": ReportCreateSerializer,
        },
        responses={201: ReportDetailSerializer, 200: ReportDetailSerializer},
    )
    def create(self, request):
        data = self.validated(ReportCreateSerializer)
        report, created = services.create_report(request.user, **data)
        return self.respond(report, status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @extend_schema(
        tags=["Reports"],
        summary="Find open reports around a position",
        description="Lets the app offer to confirm an existing report before creating a new one.",
        parameters=[NearbyQuerySerializer],
        filters=False,
        responses=NearbyReportSerializer(many=True),
    )
    @action(detail=False, pagination_class=None)
    def nearby(self, request):
        query = NearbyQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        point = services.make_point(params["latitude"], params["longitude"])
        mine = Confirmation.objects.filter(report=OuterRef("pk"), user=request.user)
        reports = (
            services.reports_near(point, params["radius"], params.get("category"))
            .annotate(is_confirmed_by_me=Exists(mine))
            .select_related("category")
            .prefetch_related("photos")[:NEARBY_LIMIT]
        )
        serializer = NearbyReportSerializer(
            reports, many=True, context=self.get_serializer_context()
        )
        return Response(serializer.data)

    @extend_schema(
        tags=["Reports"],
        summary="Get reports as GeoJSON",
        description=f"Main reports only, most urgent first, up to {MAP_LIMIT}.",
        responses=ReportFeatureSerializer(many=True),
    )
    @action(detail=False, pagination_class=None)
    def map(self, request):
        reports = self.filter_queryset(
            Report.objects.primary().select_related("category")
        ).order_by("-priority_score", "-created_at")[:MAP_LIMIT]
        return Response(ReportFeatureSerializer(reports, many=True).data)

    @extend_schema(
        tags=["Reports"],
        summary="Confirm that a reported problem exists",
        request=None,
        responses={200: ConfirmationResultSerializer, 409: CONFLICT},
    )
    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        report = services.confirm_report(self.get_object(), request.user)
        return Response(ConfirmationResultSerializer(report).data)

    @extend_schema(
        tags=["Reports"],
        summary="Withdraw my confirmation",
        responses={200: ConfirmationResultSerializer, 409: CONFLICT},
    )
    @confirm.mapping.delete
    def withdraw_confirmation(self, request, pk=None):
        report = services.withdraw_confirmation(self.get_object(), request.user)
        return Response(ConfirmationResultSerializer(report).data)

    @workflow_schema("Verify a report", "Operators and chiefs.")
    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        data = self.validated(NoteSerializer)
        return self.respond(operations.verify(self.get_object(), request.user, **data))

    @workflow_schema(
        "Reject a report",
        "Operators and chiefs. Grouped reports are released and return to triage.",
        ReasonSerializer,
    )
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        data = self.validated(ReasonSerializer)
        return self.respond(operations.reject(self.get_object(), request.user, **data))

    @workflow_schema(
        "Assign a report to a team or a team leader",
        "Operators and chiefs. Send either `team` or `leader`. A report assigned to a leader is "
        "not shown to the agents of the team. Also used to move a report to another team.",
        AssignSerializer,
    )
    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        data = self.validated(AssignSerializer)
        return self.respond(operations.assign(self.get_object(), request.user, **data))

    @workflow_schema("Start the work", "Agents and leader of the assigned team.", None)
    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return self.respond(operations.start(self.get_object(), request.user))

    @workflow_schema(
        "Resolve a report with photo evidence",
        "Agents and leader of the assigned team.",
        {"multipart/form-data": ResolveSerializer},
    )
    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser, FormParser, JSONParser])
    def resolve(self, request, pk=None):
        data = self.validated(ResolveSerializer)
        return self.respond(operations.resolve(self.get_object(), request.user, **data))

    @workflow_schema(
        "Send a resolved report back to the team",
        "Operators and chiefs, when the evidence is not sufficient.",
        ReasonSerializer,
    )
    @action(detail=True, methods=["post"], url_path="send-back")
    def send_back(self, request, pk=None):
        data = self.validated(ReasonSerializer)
        return self.respond(operations.send_back(self.get_object(), request.user, **data))

    @workflow_schema(
        "Approve the evidence and close a report", "Operators and chiefs.", NoteSerializer
    )
    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        data = self.validated(NoteSerializer)
        return self.respond(operations.close(self.get_object(), request.user, **data))

    @workflow_schema("Group a report with a main report", "Operators and chiefs.", MergeSerializer)
    @action(detail=True, methods=["post"])
    def merge(self, request, pk=None):
        primary = self.validated(MergeSerializer)["primary"]
        return self.respond(services.merge_report(self.get_object(), primary, request.user))

    @workflow_schema("Separate a report from its main report", "Operators and chiefs.", None)
    @action(detail=True, methods=["post"])
    def split(self, request, pk=None):
        return self.respond(services.split_report(self.get_object(), request.user))
