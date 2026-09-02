from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.core.models import Profile

DEMO_USERS = [
    {
        "username": "admin",
        "email": "admin@muzaguard.local",
        "password": "MuzaguardAdmin123!",
        "role": Profile.ROLE_ADMIN,
        "is_staff": True,
        "is_superuser": True,
    },
    {
        "username": "rescue_coordinator",
        "email": "rescue_coordinator@muzaguard.local",
        "password": "MuzaguardRescue123!",
        "role": Profile.ROLE_RESCUE_COORDINATOR,
        "is_staff": False,
        "is_superuser": False,
    },
    {
        "username": "viewer",
        "email": "viewer@muzaguard.local",
        "password": "MuzaguardViewer123!",
        "role": Profile.ROLE_VIEWER,
        "is_staff": False,
        "is_superuser": False,
    },
]


class Command(BaseCommand):
    help = "Create or update local demo users for dashboard authentication."

    def handle(self, *args, **options):
        user_model = get_user_model()

        self.stdout.write("Muzaguard demo dashboard users:")
        for spec in DEMO_USERS:
            user, created = user_model.objects.get_or_create(
                username=spec["username"],
                defaults={"email": spec["email"]},
            )
            user.email = spec["email"]
            user.is_staff = spec["is_staff"]
            user.is_superuser = spec["is_superuser"]
            user.set_password(spec["password"])
            user.save()

            Profile.objects.update_or_create(
                user=user,
                defaults={"role": spec["role"]},
            )

            action = "created" if created else "updated"
            self.stdout.write(
                f"- {spec['role']} ({action}): "
                f"username={spec['username']} password={spec['password']}"
            )
