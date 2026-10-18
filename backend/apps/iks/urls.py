from django.urls import path

from .views import (
    CorroborationView,
    IksReportListCreateView,
    IndicatorListView,
    UssdCallbackView,
    WhatsAppWebhookView,
)

app_name = "iks"

urlpatterns = [
    path("indicators/", IndicatorListView.as_view(), name="indicators"),
    path("reports/", IksReportListCreateView.as_view(), name="reports"),
    path("corroboration/", CorroborationView.as_view(), name="corroboration"),
    path("ussd/", UssdCallbackView.as_view(), name="ussd"),
    path("whatsapp/", WhatsAppWebhookView.as_view(), name="whatsapp"),
]
