from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("staff", views.StaffViewSet, basename="staff")
router.register("users", views.UserViewSet, basename="user")

urlpatterns = [
    path("auth/code/request/", views.CodeRequestView.as_view(), name="code-request"),
    path("auth/code/verify/", views.CodeVerifyView.as_view(), name="code-verify"),
    path("auth/login/", views.PasswordLoginView.as_view(), name="login"),
    path("auth/refresh/", views.RefreshView.as_view(), name="token-refresh"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("me/", views.MeView.as_view(), name="me"),
    *router.urls,
]
