from django.urls import path

from apps.alerts.sms_views import IncomingSmsWebhookView
from .views import (
    CorroborationView,
    IksMediaDownloadView,
    IksReportListCreateView,
    IksAudioReviewView,
    IksReportMarkReadView,
    IksUnreadCountView,
    IndicatorListView,
    UssdCallbackView,
    WhatsAppWebhookView,
)

app_name = "iks"

urlpatterns = [
    path("indicators/", IndicatorListView.as_view(), name="indicators"),
    path("reports/", IksReportListCreateView.as_view(), name="reports"),
    path("reports/unread-count/", IksUnreadCountView.as_view(), name="reports-unread"),
    path("reports/<int:pk>/read/", IksReportMarkReadView.as_view(), name="report-read"),
    path("reports/<int:pk>/review-audio/", IksAudioReviewView.as_view(), name="report-audio-review"),
    path(
        "reports/<int:report_id>/media/<int:media_id>/",
        IksMediaDownloadView.as_view(),
        name="report-media",
    ),
    path("corroboration/", CorroborationView.as_view(), name="corroboration"),
    path("sms/", IncomingSmsWebhookView.as_view(), name="sms"),
    path("ussd/", UssdCallbackView.as_view(), name="ussd"),
    path("ussd/events/", UssdCallbackView.as_view(), name="ussd-events"),
    path("whatsapp/", WhatsAppWebhookView.as_view(), name="whatsapp"),
]
