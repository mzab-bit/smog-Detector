from django.core.management.base import BaseCommand

from myapp import services
from myapp.models import City


class Command(BaseCommand):
    help = "Create the five starting cities and 30 days of hourly demo readings."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30)

    def handle(self, *args, **options):
        services.ensure_default_cities()
        total = 0
        for city in City.objects.filter(is_active=True):
            n = services.backfill_demo(city, max_hours=options["days"] * 24)
            total += n
            self.stdout.write(f"  {city.name}: {n} readings")
        self.stdout.write(self.style.SUCCESS(f"Done. {total} readings created."))
