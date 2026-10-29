from django.contrib import admin

from .models import Alert, AlertRecipient


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("device_id", "risk_level", "channel", "status", "created_at", "acknowledged_at")
    list_filter = ("status", "device_id", "risk_level", "channel")
    search_fields = ("device_id", "recipient_phone", "sandbox_message_id")


@admin.register(AlertRecipient)
class AlertRecipientAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "phone_number",
        "role",
        "preferred_channel",
        "preferred_language",
        "registered_via",
        "is_active",
        "created_at",
    )
    list_filter = ("role", "preferred_channel", "preferred_language", "registered_via", "is_active")
    search_fields = ("name", "phone_number", "village")
    readonly_fields = ("created_at", "updated_at")
