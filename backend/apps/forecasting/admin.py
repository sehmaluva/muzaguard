from django.contrib import admin

from .models import RiskAssessment


@admin.register(RiskAssessment)
class RiskAssessmentAdmin(admin.ModelAdmin):
    list_display = (
        "device_id",
        "sensor_risk_level",
        "risk_level",
        "corroboration_status",
        "corroboration_applied",
        "reading_received_at",
        "created_at",
    )
    list_filter = ("status", "risk_level", "corroboration_status", "corroboration_applied")
    search_fields = ("device_id", "explanation")
    readonly_fields = ("created_at",)
