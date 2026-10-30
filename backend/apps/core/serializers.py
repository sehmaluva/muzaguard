from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.core.models import Profile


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
            "is_active",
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
            "is_active",
            "is_staff",
            "is_superuser",
        )


class UserManageSerializer(serializers.ModelSerializer):
    """Full serializer for listing, creating, and updating EOC staff operator accounts."""
    role = serializers.ChoiceField(choices=Profile.ROLE_CHOICES, required=False)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = get_user_model()
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_active",
            "is_staff",
            "is_superuser",
            "role",
            "password",
        )
        read_only_fields = ("id", "is_staff", "is_superuser")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        try:
            profile, _ = Profile.objects.get_or_create(user=instance)
            data["role"] = profile.role
        except Exception:
            data["role"] = getattr(getattr(instance, "profile", None), "role", Profile.ROLE_VIEWER)
        return data

    def create(self, validated_data):
        role = validated_data.pop("role", Profile.ROLE_VIEWER)
        password = validated_data.pop("password", None)
        user_model = get_user_model()
        user = user_model(**validated_data)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        if role == Profile.ROLE_ADMIN:
            user.is_staff = True
        user.save()
        try:
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.role = role
            profile.save()
        except Exception:
            pass
        return user

    def update(self, instance, validated_data):
        role = validated_data.pop("role", None)
        password = validated_data.pop("password", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        if role:
            if role == Profile.ROLE_ADMIN:
                instance.is_staff = True
            try:
                profile, _ = Profile.objects.get_or_create(user=instance)
                profile.role = role
                profile.save()
            except Exception:
                pass
        instance.save()
        return instance
