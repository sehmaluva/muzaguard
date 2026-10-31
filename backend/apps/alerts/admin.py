from django.contrib import admin

from apps.core.phone_crypto import hash_phone

from .models import Alert, AlertDelivery, AlertRecipient


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("device_id", "risk_level", "channel", "status", "masked_recipient", "created_at", "acknowledged_at")
    list_filter = ("status", "device_id", "risk_level", "channel")
    search_fields = ("device_id", "sandbox_message_id")
    exclude = ("recipient_phone_ciphertext", "recipient_phone_hash")

    @admin.display(description="Recipient")
    def masked_recipient(self, obj):
        return obj.phone_masked


@admin.register(AlertDelivery)
class AlertDeliveryAdmin(admin.ModelAdmin):
    list_display = ("alert", "masked_recipient", "recipient_name", "channel", "status", "sent_at")
    search_fields = ("recipient_name", "sandbox_message_id")
    exclude = ("recipient_phone_ciphertext", "recipient_phone_hash")

    @admin.display(description="Phone")
    def masked_recipient(self, obj):
        return obj.phone_masked


@admin.register(AlertRecipient)
class AlertRecipientAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "masked_phone",
        "role",
        "preferred_channel",
        "preferred_language",
        "registered_via",
        "is_active",
        "created_at",
    )
    list_filter = ("role", "preferred_channel", "preferred_language", "registered_via", "is_active")
    search_fields = ("name", "village")
    readonly_fields = ("created_at", "updated_at", "masked_phone")
    exclude = ("phone_ciphertext", "phone_hash")

    @admin.display(description="Phone")
    def masked_phone(self, obj):
        return obj.phone_masked

    def get_search_results(self, request, queryset, search_term):
        queryset, use_distinct = super().get_search_results(request, queryset, search_term)
        digest = hash_phone(search_term)
        if digest:
            queryset = queryset | self.model.objects.filter(phone_hash=digest)
        return queryset, use_distinct
