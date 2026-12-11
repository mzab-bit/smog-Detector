"""
Scheduled task (proposal section 7): fetch new readings and send alerts.

Run it every hour with cron / Task Scheduler:
    python manage.py fetch_readings
Set the AQICN_TOKEN environment variable for live data; otherwise demo data is generated.
"""
from django.conf import settings
from django.core.management.base import BaseCommand

from myapp import services
from myapp.models import City


class Command(BaseCommand):
    help = "Fetch the latest readings for every city and send smog alert emails."

    def handle(self, *args, **options):
        services.ensure_default_cities()
        for city in City.objects.filter(is_active=True):
            reading = services.fetch_aqicn(city) if settings.AQICN_TOKEN else None
            if reading:
                self.stdout.write(f"  {city.name}: live AQI {reading.aqi}")
            elif settings.SIMULATE_DATA:
                n = services.backfill_demo(city)
                self.stdout.write(f"  {city.name}: {n} demo reading(s)")
            else:
                self.stdout.write(self.style.WARNING(f"  {city.name}: API failed, keeping last saved reading"))
        sent = services.check_alerts()
        self.stdout.write(self.style.SUCCESS(f"Done. {sent} alert email(s) sent."))
