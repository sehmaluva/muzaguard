from django.core.management.base import BaseCommand
from apps.iks.services import seed_indicators


class Command(BaseCommand):
    help = "Refresh the 20 literature indicators; creates no invented reports."

    def handle(self, *args, **options):
        seed_indicators()
        self.stdout.write(self.style.SUCCESS("Refreshed 20 indicators. No reports created."))
