from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.generics import GenericAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.common.permissions import IsChief
from apps.common.serializers import DetailSerializer

from . import services
from .models import User
from .serializers import (
    CodeRequestSerializer,
    CodeSessionSerializer,
    CodeVerifySerializer,
    IssuedCodeSerializer,
    LogoutSerializer,
    PasswordLoginSerializer,
    StaffSerializer,
    TokenPairSerializer,
    UserAccountSerializer,
    UserSerializer,
)


class CodeRequestView(GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = CodeRequestSerializer
    throttle_scope = "otp"

    @extend_schema(
        tags=["Authentication"],
        summary="Get a sign-in code",
        description=(
            "The server generates a 6-digit code valid for 5 minutes and returns it in `code`. "
            "Only its hash is stored, and a new code replaces the previous one. "
            "A number can request one code per minute and five per hour. "
            "The response is the same whether or not the phone number has an account. "
            "Team leaders, operators and chiefs sign in with a password: their code is refused."
        ),
        responses={
            202: IssuedCodeSerializer,
            400: OpenApiResponse(description="Invalid phone number or language"),
            429: OpenApiResponse(DetailSerializer, description="Too many codes requested"),
        },
    )
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = services.request_code(**serializer.validated_data)
        return Response(
            {"detail": "Use this code to sign in.", "code": code},
            status=status.HTTP_202_ACCEPTED,
        )


class CodeVerifyView(GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = CodeVerifySerializer
    throttle_scope = "login"

    @extend_schema(
        tags=["Authentication"],
        summary="Sign in with a code",
        description=(
            "Checks the last code issued for the phone number and returns the access tokens. "
            "A code works once and is blocked after five wrong attempts. "
            "Creates a citizen account on the first sign-in."
        ),
        responses={
            200: CodeSessionSerializer,
            400: OpenApiResponse(description="The code is invalid, expired or already used"),
            429: OpenApiResponse(DetailSerializer, description="Too many attempts"),
        },
    )
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, created = services.verify_code(**serializer.validated_data)
        session = {**services.issue_tokens(user), "user": user, "is_new_user": created}
        return Response(CodeSessionSerializer(session).data)


class PasswordLoginView(GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = PasswordLoginSerializer
    throttle_scope = "login"

    @extend_schema(
        tags=["Authentication"],
        summary="Sign in to the web interface",
        description="Reserved for team leaders, operators and chiefs.",
        responses={200: TokenPairSerializer, 403: DetailSerializer},
    )
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        session = {**services.issue_tokens(user), "user": user}
        return Response(TokenPairSerializer(session).data)


@extend_schema(tags=["Authentication"], summary="Renew an access token")
class RefreshView(TokenRefreshView):
    pass


class LogoutView(GenericAPIView):
    serializer_class = LogoutSerializer

    @extend_schema(
        tags=["Authentication"],
        summary="Sign out",
        description="Revokes the refresh token.",
        responses={204: None},
    )
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token = RefreshToken(serializer.validated_data["refresh"])
            if str(token.get("user_id")) == str(request.user.pk):
                token.blacklist()
        except TokenError:
            pass
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    get=extend_schema(tags=["Profile"], summary="Get my profile"),
    patch=extend_schema(tags=["Profile"], summary="Update my profile"),
)
class MeView(RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user


@extend_schema_view(
    list=extend_schema(tags=["Staff"], summary="List staff accounts"),
    retrieve=extend_schema(tags=["Staff"], summary="Get a staff account"),
    create=extend_schema(tags=["Staff"], summary="Create a staff account"),
    partial_update=extend_schema(tags=["Staff"], summary="Update or disable a staff account"),
)
class StaffViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = User.objects.exclude(role=User.Role.CITIZEN)
    serializer_class = StaffSerializer
    permission_classes = [IsChief]
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["role", "is_active"]
    search_fields = ["full_name", "phone"]
    ordering_fields = ["full_name", "created_at", "last_login"]


@extend_schema_view(
    list=extend_schema(
        tags=["Users"],
        summary="List all user accounts",
        description="Citizens and staff, most recent first. Reserved for chiefs.",
    ),
    retrieve=extend_schema(
        tags=["Users"],
        summary="Get a user account",
        description="Reserved for chiefs.",
    ),
)
class UserViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserAccountSerializer
    permission_classes = [IsChief]
    filterset_fields = ["role", "is_active", "language"]
    search_fields = ["full_name", "phone"]
    ordering_fields = ["full_name", "created_at", "last_login"]
