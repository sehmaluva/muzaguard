from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.alerts.whatsapp_client import normalize_api_version
from rest_framework import status
from rest_framework.test import APIRequestFactory, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile
from apps.core.permissions import IsAdmin, IsRescueCoordinator, IsViewerOrAbove


class AuthAPITests(APITestCase):
    def setUp(self):
        self.password = "ViewerPassword123!"
        self.user = get_user_model().objects.create_user(
            username="viewer_user",
            email="viewer@example.com",
            password=self.password,
        )
        Profile.objects.update_or_create(
            user=self.user,
            defaults={"role": Profile.ROLE_VIEWER},
        )

    def test_successful_login_returns_tokens(self):
        response = self.client.post(
            reverse("core:auth-login"),
            {"username": self.user.username, "password": self.password},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_invalid_credentials_do_not_login(self):
        response = self.client.post(
            reverse("core:auth-login"),
            {"username": self.user.username, "password": "wrong-password"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)

    def test_me_with_valid_token_returns_profile(self):
        refresh = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")

        response = self.client.get(reverse("core:auth-me"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], self.user.username)
        self.assertEqual(response.data["role"], Profile.ROLE_VIEWER)
        self.assertEqual(response.data["profile"]["role"], Profile.ROLE_VIEWER)

    def test_me_without_valid_token_is_rejected(self):
        response = self.client.get(reverse("core:auth-me"))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_token_refresh_returns_new_access_token(self):
        refresh = RefreshToken.for_user(self.user)

        response = self.client.post(
            reverse("core:auth-refresh"),
            {"refresh": str(refresh)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)

    def test_logout_blacklists_refresh_token(self):
        refresh = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")

        response = self.client.post(
            reverse("core:auth-logout"),
            {"refresh": str(refresh)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        refresh_response = self.client.post(
            reverse("core:auth-refresh"),
            {"refresh": str(refresh)},
            format="json",
        )
        self.assertEqual(refresh_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_works_without_a_live_access_token(self):
        """Access tokens expire long before refresh tokens; logout must
        still revoke the refresh token."""
        refresh = RefreshToken.for_user(self.user)

        response = self.client.post(
            reverse("core:auth-logout"),
            {"refresh": str(refresh)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_logout_rejects_a_malformed_refresh_token(self):
        response = self.client.post(
            reverse("core:auth-logout"),
            {"refresh": "not-a-jwt"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class RolePermissionTests(TestCase):
    """The role hierarchy is admin > rescue_coordinator > viewer."""

    def setUp(self):
        self.factory = APIRequestFactory()

    def _user_with_role(self, username, role):
        user = get_user_model().objects.create_user(username=username)
        Profile.objects.update_or_create(user=user, defaults={"role": role})
        # Creating the Profile via the post_save signal caches it on `user`
        # with the default `viewer` role, so re-read the user to pick up the
        # role we just set.
        return get_user_model().objects.get(pk=user.pk)

    def _granted(self, user):
        request = self.factory.get("/")
        request.user = user
        return {
            permission.__name__
            for permission in (IsAdmin, IsRescueCoordinator, IsViewerOrAbove)
            if permission().has_permission(request, None)
        }

    def test_viewer_only_reaches_viewer_level(self):
        user = self._user_with_role("role_viewer", Profile.ROLE_VIEWER)
        self.assertEqual(self._granted(user), {"IsViewerOrAbove"})

    def test_rescue_coordinator_reaches_viewer_level_too(self):
        user = self._user_with_role("role_rescue", Profile.ROLE_RESCUE_COORDINATOR)
        self.assertEqual(
            self._granted(user), {"IsRescueCoordinator", "IsViewerOrAbove"}
        )

    def test_admin_reaches_every_level(self):
        user = self._user_with_role("role_admin", Profile.ROLE_ADMIN)
        self.assertEqual(
            self._granted(user), {"IsAdmin", "IsRescueCoordinator", "IsViewerOrAbove"}
        )

    def test_anonymous_user_is_denied_everywhere(self):
        self.assertEqual(self._granted(AnonymousUser()), set())

    def test_user_without_profile_is_denied_everywhere(self):
        user = get_user_model().objects.create_user(username="role_profileless")
        user.profile.delete()
        user = get_user_model().objects.get(pk=user.pk)

        self.assertEqual(self._granted(user), set())

    def test_superuser_is_treated_as_admin(self):
        user = get_user_model().objects.create_superuser(
            username="role_superuser",
            email="superuser@example.com",
            password="SuperuserPassword123!",
        )
        user.profile.delete()
        user = get_user_model().objects.get(pk=user.pk)

        self.assertEqual(
            self._granted(user), {"IsAdmin", "IsRescueCoordinator", "IsViewerOrAbove"}
        )


class ApiErrorShapeTests(SimpleTestCase):
    def test_unknown_api_route_is_json_not_html(self):
        response = self.client.get("/api/not-a-real-route/")
        self.assertEqual(response.status_code, 404)
        self.assertIn("application/json", response["Content-Type"])
        body = response.content.lstrip().lower()
        self.assertFalse(body.startswith(b"<!doctype"))
        self.assertFalse(body.startswith(b"<html"))
        self.assertEqual(response.json()["detail"], "Request failed (404).")


class LivenessTests(SimpleTestCase):
    def test_healthz_responds_without_using_the_database(self):
        response = self.client.get("/healthz/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_dashboard_health_route_remains(self):
        self.assertEqual(reverse("api-health"), "/api/health/")

    def test_healthz_rejects_other_methods(self):
        response = self.client.post("/healthz/")

        self.assertEqual(response.status_code, 405)

    def test_pooled_connections_are_health_checked(self):
        database = settings.DATABASES["default"]
        self.assertEqual(database["CONN_MAX_AGE"], 600)
        self.assertTrue(database["CONN_HEALTH_CHECKS"])


class WhatsAppVersionTests(SimpleTestCase):
    def test_missing_or_invalid_version_falls_back_to_v26(self):
        self.assertEqual(normalize_api_version(None), "v26.0")
        self.assertEqual(normalize_api_version(""), "v26.0")
        self.assertEqual(normalize_api_version("nope"), "v26.0")
        self.assertEqual(normalize_api_version("26"), "v26.0")
