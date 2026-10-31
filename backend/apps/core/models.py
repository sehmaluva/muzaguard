from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Security audit row. Never store a phone number, ciphertext, or hash here."""

    ACTION_PHONE_SET = "phone_set"
    ACTION_PHONE_UPDATE = "phone_update"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
    )
    actor_label = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=64)
    target_model = models.CharField(max_length=64)
    target_id = models.CharField(max_length=64)
    detail = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["target_model", "target_id"], name="core_auditl_target__315580_idx"),
            models.Index(fields=["action", "created_at"], name="core_auditl_action_29a2bf_idx"),
        ]

    def __str__(self):
        who = self.actor_label or "unknown"
        return f"{self.created_at:%Y-%m-%d %H:%M:%S} {who} {self.action} {self.target_model}:{self.target_id}"


class Profile(models.Model):
    ROLE_ADMIN = "admin"
    ROLE_RESCUE_COORDINATOR = "rescue_coordinator"
    ROLE_VIEWER = "viewer"

    ROLE_CHOICES = [
        (ROLE_ADMIN, "Admin"),
        (ROLE_RESCUE_COORDINATOR, "Rescue coordinator"),
        (ROLE_VIEWER, "Viewer"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    role = models.CharField(
        max_length=32,
        choices=ROLE_CHOICES,
        default=ROLE_VIEWER,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.get_username()} ({self.role})"
