import os
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.core.models import Profile


class Command(BaseCommand):
    help = "Create or update default users (admin, rescue coordinator, viewer) for dashboard authentication."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Force reset passwords for existing users back to configured defaults.",
        )

    def handle(self, *args, **options):
        user_model = get_user_model()
        reset_passwords = options.get("reset_passwords", False)

        demo_users = [
            {
                "username": "admin",
                "email": os.environ.get("ADMIN_EMAIL", "admin@muzaguard.local"),
                "password": os.environ.get("ADMIN_PASSWORD", "admin123"),
                "role": Profile.ROLE_ADMIN,
                "is_staff": True,
                "is_superuser": True,
            },
            {
                "username": "rescue",
                "email": os.environ.get("RESCUE_EMAIL", "rescue_coordinator@muzaguard.local"),
                "password": os.environ.get("RESCUE_PASSWORD", "rescue123"),
                "role": Profile.ROLE_RESCUE_COORDINATOR,
                "is_staff": False,
                "is_superuser": False,
            },
            {
                "username": "viewer",
                "email": os.environ.get("VIEWER_EMAIL", "viewer@muzaguard.local"),
                "password": os.environ.get("VIEWER_PASSWORD", "viewer123"),
                "role": Profile.ROLE_VIEWER,
                "is_staff": False,
                "is_superuser": False,
            },
        ]

        self.stdout.write("Muzaguard dashboard default user provisioning:")
        for spec in demo_users:
            user, created = user_model.objects.get_or_create(
                username=spec["username"],
                defaults={"email": spec["email"]},
            )
            user.is_staff = spec["is_staff"]
            user.is_superuser = spec["is_superuser"]

            if created or reset_passwords or os.environ.get(f"{spec['username'].upper()}_PASSWORD"):
                user.set_password(spec["password"])
                user.save()
            else:
                user.save()

            Profile.objects.update_or_create(
                user=user,
                defaults={"role": spec["role"]},
            )

            status = "created" if created else "verified"
            self.stdout.write(
                f"- {spec['role']} ({status}): username={spec['username']} (password={spec['password'] if (created or reset_passwords) else '[preserved]'})"
            )
