from django.core.management.base import BaseCommand

from apps.alerts.models import AlertRecipient


class Command(BaseCommand):
    help = "Create test AlertRecipient rows for local development and demos."

    def handle(self, *args, **options):
        demo_recipients = [
            {"name": "TEST Primary Coordinator", "phone_number": "+263770000001", "role": AlertRecipient.ROLE_PRIMARY},
            {"name": "TEST Secondary Coordinator", "phone_number": "+263770000002", "role": AlertRecipient.ROLE_SECONDARY},
        ]
        for values in demo_recipients:
            recipient, created = AlertRecipient.objects.update_or_create(
                phone_number=values["phone_number"], defaults={**values, "is_active": True}
            )
            action = "Created" if created else "Updated"
            self.stdout.write(f"{action} test recipient: {recipient.name} ({recipient.role})")
