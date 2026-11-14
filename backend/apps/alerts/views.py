from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAdmin, IsRescueCoordinator, IsViewerOrAbove
from apps.core.phone_crypto import hash_phone, mask_phone, record_phone_audit, redact_gateway_payload

from .models import Alert, AlertDelivery, AlertRecipient, DutyContact, SmsChannelSettings
from .serializers import AlertDeliverySerializer, AlertRecipientSerializer, AlertSerializer
from apps.forecasting.decision import assess_flood_risk

from .latency import latency_csv_response
from .services import (
    ApprovalError,
    twilio_is_configured,
    NoActivePrimaryRecipients,
    approve_alert,
    check_and_escalate_unacknowledged_alerts,
    clear_station,
    get_whatsapp_client,
    recipients_for_station,
    station_is_simulated,
    reject_alert,
    retry_failed_deliveries,
    trigger_alert_for_device,
)


def _dump(serializer_cls, instance, request, many=False):
    return serializer_cls(instance, many=many, context={"request": request})


class AlertPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class AlertTriggerView(APIView):
    permission_classes = [IsRescueCoordinator]

    def post(self, request, device_id):
        try:
            alerts = trigger_alert_for_device(device_id)
        except NoActivePrimaryRecipients as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        if not alerts:
            if station_is_simulated(device_id):
                return Response(
                    {
                        "detail": "This station is simulated, so no warning was queued and no SMS was sent.",
                        "alerts": [],
                    }
                )
            assessment = assess_flood_risk(device_id)
            if assessment.risk_level in ("watch", "warning", "emergency"):
                detail = "This level was not sent again. The cooldown or all-clear is holding it."
            else:
                detail = "The station is normal, so no SMS was sent."
            return Response({"detail": detail, "alerts": []})
        return Response(_dump(AlertSerializer, alerts, request, many=True).data, status=status.HTTP_201_CREATED)


class AlertAllClearView(APIView):
    """Reset automatic alerts for one station until the level returns to normal."""

    permission_classes = [IsRescueCoordinator]

    def post(self, request, device_id):
        row = clear_station(device_id, request.user)
        return Response(
            {"device_id": device_id, "cleared_at": row.cleared_at.isoformat(), "status": "cleared"},
            status=status.HTTP_200_OK,
        )


class AlertLatencyExportView(APIView):
    """CSV of evaluation timestamps. One row per delivery, one trial per alert."""

    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        queryset = Alert.objects.all()
        device_id = request.query_params.get("device_id")
        if device_id:
            queryset = queryset.filter(device_id=device_id)
        return latency_csv_response(queryset)


class AlertListView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        queryset = Alert.objects.all()
        if request.query_params.get("device_id"):
            queryset = queryset.filter(device_id=request.query_params["device_id"])
        if request.query_params.get("status"):
            queryset = queryset.filter(status=request.query_params["status"])
        paginator = AlertPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(_dump(AlertSerializer, page, request, many=True).data)


class AlertDetailView(APIView):
    def get_permissions(self):
        if self.request.method in ("PATCH", "PUT"):
            return [IsRescueCoordinator()]
        return [IsViewerOrAbove()]

    def get(self, request, alert_id):
        alert = get_object_or_404(Alert, pk=alert_id)
        return Response(_dump(AlertSerializer, alert, request).data)

    def patch(self, request, alert_id):
        alert = get_object_or_404(Alert, pk=alert_id)
        if alert.status != Alert.STATUS_PENDING:
            return Response(
                {"detail": "Only pending alerts in the dispatch queue can have their text updated."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        message_english = request.data.get("message_english")
        message_shona = request.data.get("message_shona")
        message_sent = request.data.get("message_sent")

        updated_fields = []
        if message_english is not None:
            cleaned_en = str(message_english).strip()
            if cleaned_en:
                alert.message_english = cleaned_en
                updated_fields.append("message_english")
                if message_sent is None:
                    alert.message_sent = cleaned_en
                    updated_fields.append("message_sent")

        if message_shona is not None:
            cleaned_sn = str(message_shona).strip()
            if cleaned_sn:
                alert.message_shona = cleaned_sn
                updated_fields.append("message_shona")

        if message_sent is not None:
            cleaned_sent = str(message_sent).strip()
            if cleaned_sent:
                alert.message_sent = cleaned_sent
                if "message_sent" not in updated_fields:
                    updated_fields.append("message_sent")

        if updated_fields:
            alert.save(update_fields=updated_fields)
            # Synchronize any initial pending delivery stubs
            for delivery in alert.deliveries.filter(status=AlertDelivery.STATUS_PENDING):
                if delivery.language == AlertRecipient.LANG_SHONA and alert.message_shona:
                    delivery.message_text = alert.message_shona
                else:
                    delivery.message_text = alert.message_english or alert.message_sent
                delivery.save(update_fields=["message_text"])

        return Response(_dump(AlertSerializer, alert, request).data)


class AlertDecisionView(APIView):
    permission_classes = [IsRescueCoordinator]

    def post(self, request, alert_id, action):
        if action == "approve":
            reason = (request.data.get("reason") or "").strip()
            if not reason:
                return Response(
                    {"detail": "Say why this warning is being approved."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            alert = get_object_or_404(Alert, pk=alert_id)
            if alert.status != Alert.STATUS_PENDING:
                if alert.status in (Alert.STATUS_SENT, Alert.STATUS_FAILED) and alert.approved_by == request.user:
                    return Response(_dump(AlertSerializer, alert, request).data)
                return Response({"detail": "Only a queued warning can be approved."}, status=status.HTTP_409_CONFLICT)

            alert.approval_reason = reason
            alert.approved_by = request.user
            alert.approved_at = timezone.now()
            message_english = request.data.get("message_english")
            message_shona = request.data.get("message_shona")
            if message_english is not None and str(message_english).strip():
                alert.message_english = str(message_english).strip()
                alert.message_sent = alert.message_english
            if message_shona is not None and str(message_shona).strip():
                alert.message_shona = str(message_shona).strip()
            alert.save()

            # Execute approval and dispatches directly on backend
            try:
                alert = approve_alert(
                    alert_id,
                    request.user,
                    reason,
                    broadcast=True,
                    message_english=message_english,
                    message_shona=message_shona,
                )
            except ApprovalError as exc:
                return Response({"detail": str(exc)}, status=exc.status_code)
            return Response(_dump(AlertSerializer, alert, request).data)
        else:
            try:
                alert = reject_alert(alert_id, request.user, request.data.get("reason", ""))
            except ApprovalError as exc:
                return Response({"detail": str(exc)}, status=exc.status_code)
            return Response(_dump(AlertSerializer, alert, request).data)


class AlertApproveView(AlertDecisionView):
    def post(self, request, alert_id):
        return super().post(request, alert_id, "approve")


class AlertRejectView(AlertDecisionView):
    def post(self, request, alert_id):
        return super().post(request, alert_id, "reject")


class AlertBroadcastView(APIView):
    permission_classes = [IsRescueCoordinator]

    def post(self, request):
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            return Response(
                {"detail": "Say why this warning is being approved."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        device_id = request.data.get("device_id")
        alert_id = request.data.get("alert_id")
        message_english = request.data.get("message_english")
        message_shona = request.data.get("message_shona")

        if alert_id:
            alert = get_object_or_404(Alert, pk=alert_id)
        elif device_id:
            alert = Alert.objects.filter(device_id=device_id, status=Alert.STATUS_PENDING).first()
            if not alert:
                return Response(
                    {"detail": f"No pending flood warning queued for node {device_id}."},
                    status=status.HTTP_404_NOT_FOUND,
                )
        else:
            alert = Alert.objects.filter(status=Alert.STATUS_PENDING).first()
            if not alert:
                return Response(
                    {"detail": "No pending flood warnings queued."},
                    status=status.HTTP_404_NOT_FOUND,
                )

        scoped_recipients, block = recipients_for_station(alert.device_id)
        if alert.status == Alert.STATUS_PENDING and block:
            return Response({"detail": block}, status=status.HTTP_400_BAD_REQUEST)

        if alert.status != Alert.STATUS_PENDING:
            if alert.status in (Alert.STATUS_SENT, Alert.STATUS_FAILED) and alert.approved_by == request.user:
                return Response({
                    "status": "broadcast_sent",
                    "device_id": alert.device_id,
                    "dispatched_count": alert.total_recipients,
                    "succeeded_count": alert.succeeded_count,
                    "failed_count": alert.failed_count,
                    "detail": f"Alert #{alert.id} was already broadcast.",
                    "alert": _dump(AlertSerializer, alert, request).data,
                })
            return Response({"detail": "Only a queued warning can be approved."}, status=status.HTTP_409_CONFLICT)

        # Stage authorization metadata
        now = timezone.now()
        alert.approval_reason = reason
        alert.approved_by = request.user
        alert.approved_at = now
        if message_english is not None and str(message_english).strip():
            alert.message_english = str(message_english).strip()
            alert.message_sent = alert.message_english
        if message_shona is not None and str(message_shona).strip():
            alert.message_shona = str(message_shona).strip()

        recipients_count = scoped_recipients.count()
        alert.total_recipients = recipients_count
        alert.save()

        # Execute emergency broadcast directly on backend
        try:
            approved = approve_alert(
                alert.pk,
                request.user,
                reason,
                broadcast=True,
                message_english=message_english,
                message_shona=message_shona,
            )
        except ApprovalError as exc:
            return Response({"detail": str(exc)}, status=exc.status_code)

        return Response({
            "status": "broadcast_sent",
            "device_id": approved.device_id,
            "dispatched_count": approved.total_recipients,
            "succeeded_count": approved.succeeded_count,
            "failed_count": approved.failed_count,
            "detail": f"Emergency flood warning authorized: broadcast to {approved.total_recipients} registered community members ({approved.succeeded_count} delivered, {approved.failed_count} failed).",
            "alert": _dump(AlertSerializer, approved, request).data,
        })


class AlertDeliveryListView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request, alert_id):
        alert = get_object_or_404(Alert, pk=alert_id)
        queryset = alert.deliveries.all()
        status_param = request.query_params.get("status")
        if status_param and status_param.lower() != "all":
            queryset = queryset.filter(status=status_param.lower())
        search = (request.query_params.get("search") or request.query_params.get("q") or "").strip()
        if search:
            matched = Q(recipient_name__icontains=search)
            digest = hash_phone(search)
            if digest:
                matched |= Q(recipient_phone_hash=digest)
            queryset = queryset.filter(matched)
        return Response(_dump(AlertDeliverySerializer, queryset, request, many=True).data)


class AlertRetryFailedView(APIView):
    permission_classes = [IsRescueCoordinator]

    def post(self, request, alert_id):
        alert = get_object_or_404(Alert, pk=alert_id)
        retried_success, retried_fail = retry_failed_deliveries(alert_id, request.user)
        alert.refresh_from_db()
        return Response({
            "status": "retried",
            "retried_success": retried_success,
            "retried_fail": retried_fail,
            "detail": f"Retried {retried_success + retried_fail} failed deliveries: {retried_success} sent, {retried_fail} failed.",
            "alert": _dump(AlertSerializer, alert, request).data,
        })


class AlertAcknowledgeView(APIView):
    permission_classes = [IsRescueCoordinator]

    def post(self, request, alert_id):
        from apps.alerts.attention import acknowledge_attention
        from apps.alerts.services import ApprovalError

        try:
            alert = acknowledge_attention(alert_id, request.user)
        except ApprovalError as exc:
            return Response({"detail": str(exc)}, status=exc.status_code)
        return Response(_dump(AlertSerializer, alert, request).data)


class AlertEscalationCheckView(APIView):
    permission_classes = [IsAdmin]

    def post(self, request):
        alerts = check_and_escalate_unacknowledged_alerts()
        return Response({"count": len(alerts), "alerts": _dump(AlertSerializer, alerts, request, many=True).data})


class AlertRecipientListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        queryset = AlertRecipient.objects.all().order_by("-created_at", "name")
        if request.query_params.get("role"):
            queryset = queryset.filter(role=request.query_params["role"])
        if request.query_params.get("is_active"):
            active = request.query_params["is_active"].lower() in ("true", "1", "yes")
            queryset = queryset.filter(is_active=active)
        if request.query_params.get("channel"):
            queryset = queryset.filter(preferred_channel=request.query_params["channel"])
        if request.query_params.get("registered_via"):
            queryset = queryset.filter(registered_via=request.query_params["registered_via"])
        if request.query_params.get("ward"):
            queryset = queryset.filter(ward=request.query_params["ward"])
        if request.query_params.get("registration_status"):
            queryset = queryset.filter(registration_status=request.query_params["registration_status"])
        if request.query_params.get("community_role"):
            queryset = queryset.filter(community_role=request.query_params["community_role"])
        q = (request.query_params.get("q") or request.query_params.get("search") or "").strip()
        if q:
            matched = Q(name__icontains=q) | Q(village__icontains=q)
            digest = hash_phone(q)
            if digest:
                matched |= Q(phone_hash=digest)
            queryset = queryset.filter(matched)
        return Response(_dump(AlertRecipientSerializer, queryset, request, many=True).data)

    def post(self, request):
        serializer = AlertRecipientSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                recipient = serializer.save(registered_via=AlertRecipient.REG_WEB)
                record_phone_audit(request.user, recipient, "phone_set")
        except IntegrityError:
            return Response(
                {"phone_number": "A community member with this phone number is already registered."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            _dump(AlertRecipientSerializer, recipient, request).data,
            status=status.HTTP_201_CREATED,
        )


class AlertRecipientDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request, pk):
        recipient = get_object_or_404(AlertRecipient, pk=pk)
        return Response(_dump(AlertRecipientSerializer, recipient, request).data)

    def patch(self, request, pk):
        recipient = get_object_or_404(AlertRecipient, pk=pk)
        serializer = AlertRecipientSerializer(
            recipient, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        recipient = serializer.save()
        return Response(_dump(AlertRecipientSerializer, recipient, request).data)

    def put(self, request, pk):
        return self.patch(request, pk)

    def delete(self, request, pk):
        recipient = get_object_or_404(AlertRecipient, pk=pk)
        if request.query_params.get("purge", "").lower() == "true":
            recipient.delete()
        else:
            recipient.is_active = False
            recipient.save(update_fields=["is_active"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class AlertRecipientPhoneUpdateView(APIView):
    """Admin-only phone change. Re-encrypts, re-hashes, and writes an audit row."""

    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        return self._update(request, pk)

    def patch(self, request, pk):
        return self._update(request, pk)

    def _update(self, request, pk):
        recipient = get_object_or_404(AlertRecipient, pk=pk)
        raw = request.data.get("phone_number", "")
        normalized = ""
        from apps.core.phone_crypto import normalize_phone

        if isinstance(raw, str):
            normalized = normalize_phone(raw.strip())
        if not normalized:
            return Response(
                {"phone_number": "Enter a valid phone number."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        digest = hash_phone(normalized)
        if recipient.phone_hash == digest:
            return Response(_dump(AlertRecipientSerializer, recipient, request).data)
        if AlertRecipient.objects.filter(phone_hash=digest).exclude(pk=recipient.pk).exists():
            return Response(
                {"phone_number": "A community member with this phone number is already registered."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            with transaction.atomic():
                recipient.set_phone(normalized)
                recipient.save(update_fields=["phone_ciphertext", "phone_hash", "updated_at"])
                record_phone_audit(request.user, recipient, "phone_update")
        except IntegrityError:
            return Response(
                {"phone_number": "A community member with this phone number is already registered."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(_dump(AlertRecipientSerializer, recipient, request).data)


class WhatsAppTestSendView(APIView):
    """Directly test sending an outbound WhatsApp message via Meta Cloud API or mock."""
    permission_classes = [IsRescueCoordinator]

    def post(self, request):
        phone = (request.data.get("phone") or "").strip()
        message = (request.data.get("message") or "").strip() or "MuzaGuard Test: Early warning broadcast test."
        if not phone:
            return Response({"detail": "Phone number is required."}, status=status.HTTP_400_BAD_REQUEST)

        wa_client = get_whatsapp_client()
        masked = mask_phone(phone)
        try:
            result = wa_client.send_message(phone, message)
            return Response({
                "status": "success",
                "mode": "mock" if getattr(wa_client, "using_mock", False) else "live",
                "phone": masked,
                "result": redact_gateway_payload(result),
            })
        except Exception as exc:
            from .sanitizer import sanitize_error
            return Response({
                "status": "error",
                "mode": "mock" if getattr(wa_client, "using_mock", False) else "live",
                "phone": masked,
                "error": sanitize_error(str(exc)),
            }, status=status.HTTP_400_BAD_REQUEST)


def _duty_payload(contact: DutyContact) -> dict:
    return {
        "id": contact.pk,
        "ward": contact.ward,
        "slot": contact.slot,
        "name": contact.name,
        "phone_masked": contact.phone_masked,
        "is_active": contact.is_active,
    }


class DutyContactListCreateView(APIView):
    """Admin-only duty and backup contacts. The response never includes the full number."""

    permission_classes = [IsAdmin]

    def get(self, request):
        return Response([_duty_payload(row) for row in DutyContact.objects.all()])

    def post(self, request):
        from apps.alerts.registration import match_ward
        from apps.alerts.site import PROJECT_WARD
        from apps.core.phone_crypto import InvalidPhone

        raw_ward = str(request.data.get("ward") or "").strip()
        ward = match_ward(raw_ward) if raw_ward else PROJECT_WARD
        slot = str(request.data.get("slot") or "").strip()
        name = str(request.data.get("name") or "").strip()
        if not ward or slot not in (DutyContact.SLOT_DUTY, DutyContact.SLOT_BACKUP) or not name:
            return Response({"detail": "Ward, slot, and name are required."}, status=status.HTTP_400_BAD_REQUEST)
        contact = DutyContact(ward=ward, slot=slot, name=name, is_active=True)
        try:
            contact.set_phone(request.data.get("phone_number") or "")
        except InvalidPhone:
            return Response({"detail": "Enter a valid Zimbabwe mobile number."}, status=status.HTTP_400_BAD_REQUEST)
        DutyContact.objects.filter(ward=ward, slot=slot, is_active=True).update(is_active=False)
        contact.save()
        return Response(_duty_payload(contact), status=status.HTTP_201_CREATED)


class DutyContactDetailView(APIView):
    permission_classes = [IsAdmin]

    def patch(self, request, pk):
        contact = get_object_or_404(DutyContact, pk=pk)
        if request.data.get("is_active") is False:
            contact.is_active = False
            contact.save(update_fields=["is_active", "updated_at"])
        return Response(_duty_payload(contact))


def _sms_channel_payload(row: SmsChannelSettings) -> dict:
    return {
        "primary_provider": row.primary_provider,
        "secondary_enabled": row.secondary_enabled,
        "twilio_configured": twilio_is_configured(),
        "trial_note": "A Twilio trial account can send only to phone numbers verified in that Twilio account.",
    }


class SmsChannelSettingsView(APIView):
    """Primary SMS provider and optional second provider. No credentials are returned."""

    permission_classes = [IsRescueCoordinator]

    def get(self, request):
        return Response(_sms_channel_payload(SmsChannelSettings.load()))

    def patch(self, request):
        row = SmsChannelSettings.load()
        primary = str(request.data.get("primary_provider") or row.primary_provider).strip()
        if primary not in (SmsChannelSettings.PRIMARY_TWILIO, SmsChannelSettings.PRIMARY_AFRICASTALKING):
            return Response({"detail": "Choose Twilio or Africa's Talking."}, status=status.HTTP_400_BAD_REQUEST)
        row.primary_provider = primary
        if "secondary_enabled" in request.data:
            row.secondary_enabled = bool(request.data.get("secondary_enabled"))
        row.save(update_fields=["primary_provider", "secondary_enabled"])
        return Response(_sms_channel_payload(row))


