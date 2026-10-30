from django.urls import path

from apps.core.health import HealthCheckView
from apps.core.views import (
    LoginView,
    LogoutView,
    MeView,
    RefreshView,
    UserDetailView,
    UserListView,
)

app_name = "core"

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="auth-health"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("refresh/", RefreshView.as_view(), name="auth-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("users/", UserListView.as_view(), name="auth-users"),
    path("users/<str:lookup>/", UserDetailView.as_view(), name="auth-user-detail"),
]
