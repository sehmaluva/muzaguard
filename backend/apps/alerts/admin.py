from django.contrib import admin

from .latency import latency_csv_response
from .models import Alert, AlertDelivery, AlertRecipient


@admin.action(description="Export latency timestamps (CSV)")
def export_latency_csv(modeladmin, request, queryset):
    return latency_csv_response(queryset)


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = (
        "device_id",
        "risk_level",
        "channel",
        "status",
        "queued_at",
        "approved_at",
        "created_at",
        "acknowledged_at",
    )
    list_filter = ("status", "device_id", "risk_level", "channel")
    search_fields = ("device_id", "recipient_phone", "sandbox_message_id")
    actions = (export_latency_csv,)
    readonly_fields = ("created_at", "queued_at", "approved_at", "reading_received_at", "assessment_created_at")


@admin.register(AlertDelivery)
class AlertDeliveryAdmin(admin.ModelAdmin):
    list_display = (
        "alert",
        "channel",
        "status",
        "created_at",
        "accepted_at",
        "sent_at",
    )
    list_filter = ("status", "channel")
    search_fields = ("recipient_phone", "sandbox_message_id")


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
