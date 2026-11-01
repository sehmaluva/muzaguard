from django.contrib import admin

from apps.core.models import AuditLog, Profile


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "actor_label", "target_model", "target_id", "detail")
    list_filter = ("action", "target_model")
    search_fields = ("actor_label", "target_model", "target_id", "detail")
    readonly_fields = (
        "actor",
        "actor_label",
        "action",
        "target_model",
        "target_id",
        "detail",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "created_at", "updated_at")
    list_filter = ("role",)
    search_fields = (
        "user__username",
        "user__email",
        "user__first_name",
        "user__last_name",
    )
