from django.contrib import admin

from .models import IksMedia, IksReport, Indicator


@admin.register(Indicator)
class IndicatorAdmin(admin.ModelAdmin):
    list_display = ("code", "name_en", "name_sn", "category", "active")
    list_filter = ("category", "active")
    search_fields = ("code", "name_en", "name_sn")


@admin.register(IksReport)
class IksReportAdmin(admin.ModelAdmin):
    list_display = ("indicator", "source", "confidence", "reported_at", "read_at", "recorded_by")
    list_filter = ("source", "indicator")
    search_fields = ("indicator__code", "notes", "raw_message")
    filter_horizontal = ("matched_indicators",)


@admin.register(IksMedia)
class IksMediaAdmin(admin.ModelAdmin):
    list_display = ("report", "kind", "content_type", "size", "created_at")
    search_fields = ("filename", "content_type")
    exclude = ("data",)
