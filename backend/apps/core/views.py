from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.core.models import Profile
from apps.core.permissions import IsAdmin, IsRescueCoordinator, IsViewerOrAbove
from apps.core.serializers import MeSerializer, UserManageSerializer


class LoginView(TokenObtainPairView):
    pass


class RefreshView(TokenRefreshView):
    pass


class LogoutView(APIView):
    # Deliberately not IsAuthenticated: the access token may already have
    # expired (30 min) while the refresh token is still valid (7 days), and a
    # user must always be able to revoke it. Possessing the refresh token is
    # itself the credential, and the only effect is blacklisting that token.
    permission_classes = [AllowAny]

    class InputSerializer(serializers.Serializer):
        refresh = serializers.CharField()

    def post(self, request):
        serializer = self.InputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            RefreshToken(serializer.validated_data["refresh"]).blacklist()
        except TokenError as exc:
            raise serializers.ValidationError(
                {"refresh": "Invalid or expired refresh token."}
            ) from exc

        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        Profile.objects.get_or_create(user=request.user)
        return Response(MeSerializer(request.user).data)


class UserListView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsRescueCoordinator()]
        return [IsAuthenticated(), IsViewerOrAbove()]

    def get(self, request):
        user_model = get_user_model()
        users = list(user_model.objects.all().order_by("-is_active", "username"))
        for u in users:
            try:
                Profile.objects.get_or_create(user=u)
            except Exception:
                pass
        return Response(UserManageSerializer(users, many=True).data)

    def post(self, request):
        serializer = UserManageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        caller_profile = getattr(request.user, "profile", None)
        caller_is_admin = request.user.is_superuser or (caller_profile and caller_profile.role == Profile.ROLE_ADMIN)

        # Non-admin cannot create an admin account
        if serializer.validated_data.get("role") == Profile.ROLE_ADMIN and not caller_is_admin:
            return Response(
                {"detail": "Administrator privilege required to create an administrator account."},
                status=status.HTTP_403_FORBIDDEN,
            )

        user = serializer.save()
        return Response(UserManageSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    permission_classes = [IsAuthenticated, IsRescueCoordinator]

    def _get_user(self, lookup):
        user_model = get_user_model()
        if str(lookup).isdigit():
            user = user_model.objects.filter(pk=int(lookup)).first()
            if user:
                return user
        return get_object_or_404(user_model, username=lookup)

    def get(self, request, lookup):
        user = self._get_user(lookup)
        try:
            Profile.objects.get_or_create(user=user)
        except Exception:
            pass
        return Response(UserManageSerializer(user).data)

    def patch(self, request, lookup):
        user = self._get_user(lookup)
        caller_profile = getattr(request.user, "profile", None)
        caller_is_admin = request.user.is_superuser or (caller_profile and caller_profile.role == Profile.ROLE_ADMIN)
        target_profile = getattr(user, "profile", None)
        target_is_admin = user.is_superuser or (target_profile and target_profile.role == Profile.ROLE_ADMIN)

        # Protection: Only admins can alter another administrator's profile or status
        if target_is_admin and not caller_is_admin and request.user.pk != user.pk:
            return Response(
                {"detail": "Only administrators can edit another administrator's account."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Protection: Non-admins cannot promote someone to admin
        requested_role = request.data.get("role")
        if requested_role == Profile.ROLE_ADMIN and not caller_is_admin:
            return Response(
                {"detail": "Administrator privilege required to assign the administrator role."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = UserManageSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated_user = serializer.save()
        return Response(UserManageSerializer(updated_user).data)

    def put(self, request, lookup):
        return self.patch(request, lookup)

    def delete(self, request, lookup):
        user = self._get_user(lookup)
        if request.user.pk == user.pk:
            return Response(
                {"detail": "You cannot delete your own active session account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        caller_profile = getattr(request.user, "profile", None)
        caller_is_admin = request.user.is_superuser or (caller_profile and caller_profile.role == Profile.ROLE_ADMIN)
        if not caller_is_admin:
            return Response(
                {"detail": "Administrator privilege required to delete staff accounts."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if user.is_superuser:
            return Response(
                {"detail": "Protected system superuser accounts cannot be deleted."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if request.query_params.get("purge", "").lower() == "true":
            user.delete()
        else:
            user.is_active = False
            user.save(update_fields=["is_active"])

        return Response(status=status.HTTP_204_NO_CONTENT)
