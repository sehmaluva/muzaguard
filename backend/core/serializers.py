from django.contrib.auth import get_user_model
from rest_framework import serializers

from backend.apps.core.models import Profile


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = ("role",)


class MeSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="profile.role", read_only=True)
    profile = ProfileSerializer(read_only=True)

    class Meta:
        model = get_user_model()
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_staff",
            "is_superuser",
            "role",
            "profile",
        )
        # `role` and `profile` are declared above with read_only=True; listing
        # them here as well would clash with DRF's extra_kwargs assertion.
        read_only_fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_staff",
            "is_superuser",
        )
