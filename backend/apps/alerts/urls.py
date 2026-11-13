from django.urls import path

from .sms_views import IncomingSmsWebhookView
from .views import (
    AlertAcknowledgeView,
    AlertApproveView,
    AlertBroadcastView,
    AlertDeliveryListView,
    AlertDetailView,
    DutyContactDetailView,
    DutyContactListCreateView,
    AlertEscalationCheckView,
    AlertLatencyExportView,
    AlertListView,
    AlertRecipientDetailView,
    AlertRecipientListCreateView,
    AlertRecipientPhoneUpdateView,
    AlertRejectView,
    AlertRetryFailedView,
    SmsChannelSettingsView,
    AlertAllClearView,
    AlertTriggerView,
    WhatsAppTestSendView,
)

app_name = "alerts"

urlpatterns = [
    path("latency-trials.csv", AlertLatencyExportView.as_view(), name="latency-trials"),
    path("trigger/<str:device_id>/", AlertTriggerView.as_view(), name="trigger"),
    path("all-clear/<str:device_id>/", AlertAllClearView.as_view(), name="all-clear"),
    path("escalate-check/", AlertEscalationCheckView.as_view(), name="escalate-check"),
    path("sms/incoming/", IncomingSmsWebhookView.as_view(), name="sms-incoming"),
    path("sms-channels/", SmsChannelSettingsView.as_view(), name="sms-channels"),
    path("duty-contacts/", DutyContactListCreateView.as_view(), name="duty-contacts"),
    path("duty-contacts/<int:pk>/", DutyContactDetailView.as_view(), name="duty-contact-detail"),
    path("recipients/", AlertRecipientListCreateView.as_view(), name="recipients"),
    path("recipients/<int:pk>/phone/", AlertRecipientPhoneUpdateView.as_view(), name="recipient-phone"),
    path("recipients/<int:pk>/", AlertRecipientDetailView.as_view(), name="recipient-detail"),
    path("broadcast/", AlertBroadcastView.as_view(), name="broadcast"),
    path("test-whatsapp/", WhatsAppTestSendView.as_view(), name="test-whatsapp"),
    path("<int:alert_id>/approve/", AlertApproveView.as_view(), name="approve"),
    path("<int:alert_id>/reject/", AlertRejectView.as_view(), name="reject"),
    path("<int:alert_id>/acknowledge/", AlertAcknowledgeView.as_view(), name="acknowledge"),
    path("<int:alert_id>/deliveries/", AlertDeliveryListView.as_view(), name="deliveries"),
    path("<int:alert_id>/retry-failed/", AlertRetryFailedView.as_view(), name="retry-failed"),
    path("<int:alert_id>/", AlertDetailView.as_view(), name="detail"),
    path("", AlertListView.as_view(), name="list"),
]
