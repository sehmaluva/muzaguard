from datetime import timedelta
from django.core.management.base import BaseCommand
from django.contrib.gis.geos import Point
from django.utils import timezone

from apps.iks.models import IksReport, Indicator


class Command(BaseCommand):
    help = "Seeds realistic multi-modal IKS reports for Chadereka Ward 1 demo."

    def handle(self, *args, **options):
        now = timezone.now()
        muddy = Indicator.objects.filter(code="river_muddy").first()
        ants = Indicator.objects.filter(code="ants_moving").first()
        frogs = Indicator.objects.filter(code="frogs_calling").first()
        hippos = Indicator.objects.filter(code="hippos_leaving").first()
        rain = Indicator.objects.filter(code="continuous_rain").first()

        if not muddy or not ants:
            self.stdout.write(self.style.ERROR("Indicators not found. Run migrations first."))
            return

        reports_data = [
            {
                "indicator": muddy,
                "source": IksReport.SOURCE_WHATSAPP,
                "confidence": 5,
                "location": Point(31.062, -16.398, srid=4326),
                "reported_at": now - timedelta(minutes=25),
                "phone": "+263771998877",
                "media_type": IksReport.MEDIA_IMAGE,
                "media_url": "https://images.unsplash.com/photo-1544984243-ec57ea16fe25?auto=format&fit=crop&w=800&q=80",
                "media_caption": "Musengezi river is muddy and brown, rising over the north gauge bank.",
                "media_mime_type": "image/jpeg",
                "notes": "Sent via Meta WhatsApp Business Cloud API with field photo attached.",
                "raw_message": "river_muddy 5 -16.398 31.062 [image attached]",
            },
            {
                "indicator": ants,
                "source": IksReport.SOURCE_WHATSAPP,
                "confidence": 4,
                "location": Point(31.045, -16.412, srid=4326),
                "reported_at": now - timedelta(hours=1, minutes=10),
                "phone": "+263772112233",
                "media_type": IksReport.MEDIA_AUDIO,
                "media_url": "https://actions.google.com/sounds/v1/water/rain_heavy.ogg",
                "media_caption": "Voice note: Masvosve akawanda achikwira kumakomo emukati. Ants moving in dense lines towards ridges.",
                "media_mime_type": "audio/ogg",
                "notes": "Voice note recorded by community elder in Chadereka Village B.",
                "raw_message": "[Voice note 0:24s in Shona]",
            },
            {
                "indicator": frogs,
                "source": IksReport.SOURCE_USSD,
                "confidence": 4,
                "location": Point(31.050, -16.400, srid=4326),
                "reported_at": now - timedelta(hours=2, minutes=30),
                "phone": "+263773445566",
                "media_type": IksReport.MEDIA_NONE,
                "media_url": "",
                "media_caption": "",
                "media_mime_type": "",
                "notes": "Feature phone session via USSD *384*1# callback.",
                "raw_message": "USSD dial *384# -> Menu 1 (Insects/Animals) -> 2 (Frogs) -> Conf: 4",
            },
            {
                "indicator": rain,
                "source": IksReport.SOURCE_FOCAL_PERSON,
                "confidence": 5,
                "location": Point(31.055, -16.405, srid=4326),
                "reported_at": now - timedelta(hours=3, minutes=15),
                "phone": "",
                "media_type": IksReport.MEDIA_NONE,
                "media_url": "",
                "media_caption": "",
                "media_mime_type": "",
                "notes": "Ward focal coordinator physical inspection: continuous downpour for 7 hours.",
                "raw_message": "Focal station manual inspection entry",
            },
            {
                "indicator": hippos,
                "source": IksReport.SOURCE_WHATSAPP,
                "confidence": 4,
                "location": Point(31.070, -16.390, srid=4326),
                "reported_at": now - timedelta(hours=5),
                "phone": "+263774889900",
                "media_type": IksReport.MEDIA_IMAGE,
                "media_url": "https://images.unsplash.com/photo-1518709268805-4e9042af9f23?auto=format&fit=crop&w=800&q=80",
                "media_caption": "Mvuu dzabuda mumakungwa. Two hippos observed on upper river banks.",
                "media_mime_type": "image/jpeg",
                "notes": "Verified sighting from riverside cattle herders.",
                "raw_message": "hippos_leaving 4 -16.390 31.070",
            },
        ]

        count = 0
        for item in reports_data:
            phone = item.pop("phone", "")
            report, created = IksReport.objects.update_or_create(
                indicator=item["indicator"],
                source=item["source"],
                reported_at=item["reported_at"],
                defaults=item,
            )
            if phone:
                report.set_reporter_phone(phone)
                report.save(update_fields=["reporter_phone_ciphertext", "reporter_phone_hash", "reporter_phone_legacy_sha256"])
            count += 1

        self.stdout.write(self.style.SUCCESS(f"Seeded {count} multi-modal IKS reports successfully."))
