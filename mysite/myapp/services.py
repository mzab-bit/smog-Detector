"""
Data layer services (proposal section 7, "Working of the System"):

1. Collect  - fetch readings from the AQICN API, or generate demo readings
2. Process  - validate the data and calculate the AQI
3. Store    - save each reading with city and time
4. Display  - helpers that prepare data for pages and the REST API
5. Alert    - email users whose alert limit has been crossed
"""
import json
import logging
import math
import random
import urllib.parse
import urllib.request
from collections import OrderedDict
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from . import aqi as aqi_engine
from .models import Alert, AlertLog, City, Reading

log = logging.getLogger(__name__)

# Starting cities (proposal section 4)
DEFAULT_CITIES = [
    {"name": "Lahore", "slug": "lahore", "latitude": 31.5204, "longitude": 74.3587, "aqicn_station": "lahore"},
    {"name": "Faisalabad", "slug": "faisalabad", "latitude": 31.4504, "longitude": 73.1350, "aqicn_station": "faisalabad"},
    {"name": "Karachi", "slug": "karachi", "latitude": 24.8607, "longitude": 67.0011, "aqicn_station": "karachi"},
    {"name": "Islamabad", "slug": "islamabad", "latitude": 33.6844, "longitude": 73.0479, "aqicn_station": "islamabad"},
    {"name": "Multan", "slug": "multan", "latitude": 30.1575, "longitude": 71.5249, "aqicn_station": "multan"},
]

# Typical winter PM2.5 level and climate used by the demo data generator.
DEMO_PROFILE = {
    "lahore": {"pm25": 175, "temp": 24.5, "temp_amp": 9.5},
    "faisalabad": {"pm25": 150, "temp": 24.5, "temp_amp": 9.5},
    "multan": {"pm25": 135, "temp": 26.0, "temp_amp": 9.0},
    "islamabad": {"pm25": 65, "temp": 21.5, "temp_amp": 9.0},
    "karachi": {"pm25": 48, "temp": 27.0, "temp_amp": 4.5},
}

# Smog season: October to January is worst (proposal section 1).
MONTH_FACTOR = {1: 0.95, 2: 0.7, 3: 0.45, 4: 0.35, 5: 0.35, 6: 0.3,
                7: 0.25, 8: 0.25, 9: 0.35, 10: 0.75, 11: 1.1, 12: 1.0}

MAX_BACKFILL_HOURS = 30 * 24


def ensure_default_cities():
    for data in DEFAULT_CITIES:
        City.objects.get_or_create(slug=data["slug"], defaults=data)


# ---------------------------------------------------------------------------
# 1. Collect - demo data generator
# ---------------------------------------------------------------------------

def _rng(*parts):
    return random.Random("|".join(str(p) for p in parts))


def demo_reading(city, when):
    """Return realistic, repeatable demo values for one city at one hour."""
    profile = DEMO_PROFILE.get(city.slug, {"pm25": 100, "temp": 24, "temp_amp": 8})
    local = timezone.localtime(when)
    hour = local.hour + local.minute / 60

    # day-to-day weather changes (smoothly blended between days)
    day = local.date().toordinal()
    today = _rng(city.slug, "day", day).uniform(0.6, 1.4)
    tomorrow = _rng(city.slug, "day", day + 1).uniform(0.6, 1.4)
    day_factor = today + (tomorrow - today) * (hour / 24)

    # smog is worst at night and early morning, lowest in the afternoon
    diurnal = 1 + 0.28 * math.cos(2 * math.pi * (hour - 7) / 24) + 0.12 * math.cos(2 * math.pi * (hour - 22) / 12)
    noise = _rng(city.slug, "hour", local.strftime("%Y%m%d%H")).gauss(1, 0.07)
    season = MONTH_FACTOR[local.month]

    pm25 = max(3.0, profile["pm25"] * day_factor * diurnal * noise * season)
    r = _rng(city.slug, "extra", local.strftime("%Y%m%d%H"))
    pm10 = pm25 * r.uniform(1.5, 1.9)
    co = 0.4 + pm25 / 85 * r.uniform(0.8, 1.2)
    no2 = 12 + pm25 * 0.17 * r.uniform(0.8, 1.2)

    month_temp = profile["temp"] + profile["temp_amp"] * math.cos(2 * math.pi * (local.month - 7) / 12)
    temperature = month_temp + 5.5 * math.cos(2 * math.pi * (hour - 15) / 24) + r.gauss(0, 0.6)
    humidity = min(98, max(20, 62 - (temperature - month_temp) * 3.2 + r.gauss(0, 4)))

    return {
        "pm25": round(pm25, 1),
        "pm10": round(pm10, 0),
        "co": round(co, 2),
        "no2": round(no2, 0),
        "temperature": round(temperature, 1),
        "humidity": round(humidity, 0),
    }


def build_reading(city, when, values, source):
    """2. Process - validate the values and calculate the AQI."""
    pm25 = values.get("pm25")
    if pm25 is None or pm25 < 0 or pm25 > 1000:
        return None
    result = aqi_engine.calculate(
        pm25=pm25, pm10=values.get("pm10"), co=values.get("co"), no2=values.get("no2")
    )
    return Reading(
        city=city,
        recorded_at=when,
        aqi=result["aqi"],
        main_pollutant=result["main_pollutant"],
        source=source,
        **values,
    )


def hour_floor(dt):
    return dt.replace(minute=0, second=0, microsecond=0)


def backfill_demo(city, until=None, max_hours=MAX_BACKFILL_HOURS):
    """Generate hourly demo readings from the last saved reading up to now."""
    until = hour_floor(until or timezone.now())
    last = city.readings.order_by("-recorded_at").values_list("recorded_at", flat=True).first()
    start = until - timedelta(hours=max_hours - 1)
    if last and last + timedelta(hours=1) > start:
        start = hour_floor(last) + timedelta(hours=1)
    rows = []
    t = start
    while t <= until:
        reading = build_reading(city, t, demo_reading(city, t), Reading.SOURCE_DEMO)
        if reading:
            rows.append(reading)
        t += timedelta(hours=1)
    if rows:
        Reading.objects.bulk_create(rows, ignore_conflicts=True, batch_size=500)
    return len(rows)


# ---------------------------------------------------------------------------
# 1. Collect - live data from the AQICN API
# ---------------------------------------------------------------------------

def fetch_aqicn(city, token=None, timeout=8):
    """Fetch the current reading for a city from api.waqi.info. Returns a saved Reading or None."""
    token = token or settings.AQICN_TOKEN
    if not token:
        return None
    station = urllib.parse.quote(city.aqicn_station or city.slug)
    url = f"https://api.waqi.info/feed/{station}/?token={urllib.parse.quote(token)}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # network error, timeout, bad JSON
        log.warning("AQICN fetch failed for %s: %s", city, exc)
        return None
    if payload.get("status") != "ok":
        log.warning("AQICN returned an error for %s: %s", city, payload.get("data"))
        return None

    iaqi = payload["data"].get("iaqi", {})

    def value(key):
        item = iaqi.get(key)
        return float(item["v"]) if item and "v" in item else None

    # AQICN returns sub-indices for pollutants, so convert them back to concentrations.
    values = {
        "pm25": aqi_engine.concentration_from_index("pm25", value("pm25")),
        "pm10": aqi_engine.concentration_from_index("pm10", value("pm10")),
        "co": aqi_engine.concentration_from_index("co", value("co")),
        "no2": aqi_engine.concentration_from_index("no2", value("no2")),
        "temperature": value("t"),
        "humidity": value("h"),
    }
    when = hour_floor(timezone.now())
    reading = build_reading(city, when, values, Reading.SOURCE_API)
    if reading is None:
        return None
    Reading.objects.filter(city=city, recorded_at=when).delete()
    reading.save()
    return reading


# ---------------------------------------------------------------------------
# Keep data up to date
# ---------------------------------------------------------------------------

def ensure_fresh(force=False):
    """
    Called by pages and the API. Makes sure every city has a reading for the current hour.
    Runs at most once every 5 minutes (cached) so pages stay fast.
    """
    if not City.objects.exists():
        force = True
    if not force and cache.get("smog:fresh"):
        return 0
    cache.set("smog:fresh", True, 300)
    ensure_default_cities()
    created = 0
    now_hour = hour_floor(timezone.now())
    for city in City.objects.filter(is_active=True):
        latest = city.readings.order_by("-recorded_at").values_list("recorded_at", flat=True).first()
        if latest and latest >= now_hour:
            continue
        if settings.AQICN_TOKEN and fetch_aqicn(city):
            created += 1
            continue
        # Reliability: if the API fails we keep showing the last saved reading,
        # unless demo mode is switched on.
        if settings.SIMULATE_DATA:
            with transaction.atomic():
                created += backfill_demo(city)
    if created:
        check_alerts()
    return created


# ---------------------------------------------------------------------------
# 5. Alert
# ---------------------------------------------------------------------------

def check_alerts(now=None):
    """Send an email for every active alert whose city AQI is at or above the user's limit."""
    now = now or timezone.now()
    cooldown = timedelta(hours=settings.ALERT_COOLDOWN_HOURS)
    sent = 0
    for alert in Alert.objects.filter(is_active=True).select_related("user", "city"):
        reading = alert.city.latest_reading
        if not reading or reading.aqi < alert.aqi_limit or not alert.user.email:
            continue
        if now - reading.recorded_at > timedelta(hours=3):
            continue  # old data, do not alert
        if alert.last_sent_at and now - alert.last_sent_at < cooldown:
            continue
        level = aqi_engine.level_for(reading.aqi)
        send_mail(
            subject=f"Smog alert: {alert.city.name} AQI is {reading.aqi} ({level['name']})",
            message=(
                f"Hello,\n\nThe air quality in {alert.city.name} has reached AQI {reading.aqi} "
                f"({level['name']}), which is above your alert limit of {alert.aqi_limit}.\n\n"
                f"PM2.5: {reading.pm25} µg/m³\n"
                f"Advice: {level['general']}\n"
                f"Children: {level['children']}\n"
                f"Asthma patients: {level['asthma']}\n\n"
                "Stay safe,\nSmog Detector"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[alert.user.email],
            fail_silently=True,
        )
        alert.last_sent_at = now
        alert.save(update_fields=["last_sent_at"])
        AlertLog.objects.create(alert=alert, email=alert.user.email, city_name=alert.city.name, aqi=reading.aqi)
        sent += 1
    return sent


# ---------------------------------------------------------------------------
# 4. Display helpers
# ---------------------------------------------------------------------------

RANGES = {"24h": 24, "7d": 7 * 24, "30d": 30 * 24}


def reading_to_dict(reading):
    if reading is None:
        return None
    level = aqi_engine.level_for(reading.aqi)
    return {
        "city": reading.city.name,
        "city_slug": reading.city.slug,
        "aqi": reading.aqi,
        "level": level["name"],
        "level_key": level["key"],
        "color": level["color"],
        "advice": level["advice"],
        "scale_pct": aqi_engine.scale_position(reading.aqi),
        "main_pollutant": aqi_engine.POLLUTANT_NAMES.get(reading.main_pollutant, reading.main_pollutant),
        "pm25": reading.pm25,
        "pm10": reading.pm10,
        "co": reading.co,
        "no2": reading.no2,
        "temperature": reading.temperature,
        "humidity": reading.humidity,
        "source": reading.get_source_display(),
        "recorded_at": timezone.localtime(reading.recorded_at).isoformat(),
        "is_stale": timezone.now() - reading.recorded_at > timedelta(hours=2),
    }


def history(city, range_key="24h"):
    """Chart data: an hourly (or daily) AQI line and daily average bars."""
    hours = RANGES.get(range_key, 24)
    since = timezone.now() - timedelta(hours=hours)
    readings = list(
        city.readings.filter(recorded_at__gte=since)
        .order_by("recorded_at")
        .values("recorded_at", "aqi", "pm25", "pm10", "temperature", "humidity")
    )

    daily = OrderedDict()
    for r in readings:
        day = timezone.localtime(r["recorded_at"]).date()
        daily.setdefault(day, []).append(r)

    daily_points = []
    for day, rows in daily.items():
        avg_pm25 = sum(x["pm25"] for x in rows) / len(rows)
        daily_points.append({
            "date": day.isoformat(),
            "label": day.strftime("%d %b"),
            "avg_pm25": round(avg_pm25, 1),
            # official daily AQI uses the 24-hour PM2.5 average
            "avg_aqi": aqi_engine.sub_index("pm25", avg_pm25),
            "max_aqi": max(x["aqi"] for x in rows),
        })

    if range_key == "30d":
        line = [
            {"label": d["label"], "aqi": d["avg_aqi"], "pm25": d["avg_pm25"]} for d in daily_points
        ]
    else:
        fmt = "%H:%M" if range_key == "24h" else "%d %b %H:%M"
        line = [
            {
                "label": timezone.localtime(r["recorded_at"]).strftime(fmt),
                "aqi": r["aqi"],
                "pm25": r["pm25"],
                "pm10": r["pm10"],
                "temperature": r["temperature"],
                "humidity": r["humidity"],
            }
            for r in readings
        ]

    aqis = [r["aqi"] for r in readings]
    summary = None
    if aqis:
        summary = {
            "min": min(aqis),
            "max": max(aqis),
            "avg": round(sum(aqis) / len(aqis)),
            "hours_unhealthy": sum(1 for a in aqis if a > 150),
            "count": len(aqis),
        }
    return {"city": city.name, "range": range_key, "line": line, "daily": daily_points, "summary": summary}


def last_24h_pm25(city):
    since = timezone.now() - timedelta(hours=24)
    return list(
        city.readings.filter(recorded_at__gt=since).order_by("recorded_at").values_list("pm25", flat=True)
    )
