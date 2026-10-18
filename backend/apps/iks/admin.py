from django.contrib import admin

from .models import IksReport, Indicator


@admin.register(Indicator)
class IndicatorAdmin(admin.ModelAdmin):
    list_display = ("code", "name_en", "name_sn", "category", "active")
    list_filter = ("category", "active")
    search_fields = ("code", "name_en", "name_sn")


@admin.register(IksReport)
class IksReportAdmin(admin.ModelAdmin):
    list_display = ("indicator", "source", "confidence", "reported_at", "recorded_by")
    list_filter = ("source", "indicator")
    search_fields = ("indicator__code", "notes")
