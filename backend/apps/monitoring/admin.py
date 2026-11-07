from django.contrib import admin

from apps.monitoring.models import MonitoringNode


@admin.register(MonitoringNode)
class MonitoringNodeAdmin(admin.ModelAdmin):
    list_display = ("device_id", "name", "ward", "is_simulated", "has_node_key", "updated_at")
    list_filter = ("is_simulated", "ward")
    search_fields = ("device_id", "name", "village")
    readonly_fields = ("node_key_hash", "created_at", "updated_at")

    @admin.display(boolean=True, description="Node key")
    def has_node_key(self, obj):
        return bool(obj.node_key_hash)
