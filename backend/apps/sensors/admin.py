from django.contrib import admin

from apps.sensors.models import SensorReading


@admin.register(SensorReading)
class SensorReadingAdmin(admin.ModelAdmin):
    list_display = (
        "device_id",
        "water_level_cm",
        "rainfall_mm",
        "soil_moisture_pct",
        "is_simulated",
        "recorded_at",
    )
    list_filter = ("is_simulated", "device_id")
    search_fields = ("device_id",)
    date_hierarchy = "recorded_at"
