from django.conf import settings

from .models import City


def site_context(request):
    return {
        "nav_cities": City.objects.filter(is_active=True),
        "demo_mode": settings.SIMULATE_DATA and not settings.AQICN_TOKEN,
    }
