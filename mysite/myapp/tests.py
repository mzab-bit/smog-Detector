"""
Testing plan (proposal section 11).

Run with:  python manage.py test
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import aqi, ml, services
from .models import Alert, City, Prediction, Reading


class AQICalculationTests(TestCase):
    """Unit tests: AQI calculation at every breakpoint."""

    def test_pm25_breakpoints(self):
        cases = [
            (0.0, 0), (9.0, 50), (9.1, 51), (35.4, 100), (35.5, 101), (55.4, 150),
            (55.5, 151), (125.4, 200), (125.5, 201), (225.4, 300), (225.5, 301), (325.4, 500),
        ]
        for concentration, expected in cases:
            with self.subTest(pm25=concentration):
                self.assertEqual(aqi.sub_index("pm25", concentration), expected)

    def test_values_between_ranges_are_truncated(self):
        # 9.05 is truncated to 9.0 (EPA rule) and must not fall into a gap
        self.assertEqual(aqi.sub_index("pm25", 9.05), 50)

    def test_above_scale_is_capped(self):
        self.assertEqual(aqi.sub_index("pm25", 600), 500)

    def test_highest_pollutant_is_reported(self):
        result = aqi.calculate(pm25=10, pm10=300)
        self.assertEqual(result["main_pollutant"], "pm10")
        self.assertEqual(result["aqi"], aqi.sub_index("pm10", 300))

    def test_levels(self):
        self.assertEqual(aqi.level_for(42)["name"], "Good")
        self.assertEqual(aqi.level_for(120)["name"], "Unhealthy for sensitive groups")
        self.assertEqual(aqi.level_for(450)["name"], "Hazardous")

    def test_inverse_conversion(self):
        self.assertAlmostEqual(aqi.concentration_from_index("pm25", 100), 35.4, places=1)


class AIModelTests(TestCase):
    """The trained .pkl model loads and gives sensible predictions."""

    def test_model_loads(self):
        info = ml.model_info()
        self.assertEqual(info["algorithm"], "LinearRegression")
        self.assertEqual([f["name"] for f in info["features"]], ml.FEATURES)

    def test_prediction_increases_with_pollution(self):
        clean = ml.predict({"min": 10, "max": 40, "q1": 15, "q3": 30, "stdev": 8, "count": 24})
        smoggy = ml.predict({"min": 120, "max": 400, "q1": 180, "q3": 300, "stdev": 70, "count": 24})
        self.assertLess(clean["pm25"], smoggy["pm25"])
        self.assertGreater(smoggy["aqi"], clean["aqi"])

    def test_validation(self):
        errors = ml.validate({"min": 50, "max": 40, "q1": 45, "q3": 42, "stdev": 3, "count": 24})
        self.assertTrue(errors)

    def test_features_from_values(self):
        features = ml.features_from_values([10, 20, 30, 40, 50])
        self.assertEqual(features["min"], 10)
        self.assertEqual(features["max"], 50)
        self.assertEqual(features["count"], 5)


class DataAndAlertTests(TestCase):
    """Integration tests: data storage and email alerts."""

    def setUp(self):
        services.ensure_default_cities()
        self.city = City.objects.get(slug="lahore")

    def test_backfill_creates_hourly_readings(self):
        created = services.backfill_demo(self.city, max_hours=48)
        self.assertEqual(created, 48)
        self.assertEqual(Reading.objects.filter(city=self.city).count(), 48)
        # running again creates nothing new
        self.assertEqual(services.backfill_demo(self.city, max_hours=48), 0)

    def test_alert_email_sent_once(self):
        user = get_user_model().objects.create_user("a@b.com", "a@b.com", "pass12345!")
        Alert.objects.create(user=user, city=self.city, aqi_limit=100)
        Reading.objects.create(city=self.city, pm25=150, aqi=210, recorded_at=timezone.now())
        self.assertEqual(services.check_alerts(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Lahore", mail.outbox[0].subject)
        # cooldown: no second email straight away
        self.assertEqual(services.check_alerts(), 0)

    def test_no_alert_below_limit(self):
        user = get_user_model().objects.create_user("c@d.com", "c@d.com", "pass12345!")
        Alert.objects.create(user=user, city=self.city, aqi_limit=300)
        Reading.objects.create(city=self.city, pm25=60, aqi=153, recorded_at=timezone.now())
        self.assertEqual(services.check_alerts(), 0)

    def test_old_reading_does_not_alert(self):
        user = get_user_model().objects.create_user("e@f.com", "e@f.com", "pass12345!")
        Alert.objects.create(user=user, city=self.city, aqi_limit=100)
        Reading.objects.create(city=self.city, pm25=150, aqi=210, recorded_at=timezone.now() - timedelta(hours=10))
        self.assertEqual(services.check_alerts(), 0)


@override_settings(SIMULATE_DATA=True, AQICN_TOKEN="")
class SystemTests(TestCase):
    """System tests: pages, accounts and the REST API."""

    def setUp(self):
        cache.clear()

    def test_public_pages(self):
        for name in ("home", "history", "compare", "map", "predict", "health", "service", "contact", "login", "signup"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_api(self):
        data = self.client.get("/api/cities/").json()
        self.assertEqual(data["count"], 5)
        latest = self.client.get("/api/cities/lahore/latest/").json()
        self.assertIn("aqi", latest)
        self.assertEqual(self.client.get("/api/cities/nowhere/latest/").status_code, 404)
        self.assertEqual(self.client.get("/api/cities/lahore/history/?range=1y").status_code, 400)

    def test_api_predict(self):
        response = self.client.get("/api/predict/", {"min": 60, "max": 260, "q1": 110, "q3": 190, "stdev": 55, "count": 24})
        self.assertEqual(response.status_code, 200)
        self.assertIn("predicted_pm25", response.json())
        self.assertEqual(self.client.get("/api/predict/", {"min": 1}).status_code, 400)

    def test_predict_page_saves_prediction(self):
        self.client.post(reverse("predict"), {"min": 62, "max": 268, "q1": 118, "q3": 196, "stdev": 54, "count": 24})
        self.assertEqual(Prediction.objects.count(), 1)

    def test_signup_login_favourite_and_alert(self):
        self.client.post(reverse("signup"), {
            "full_name": "Test User", "email": "test@example.com",
            "password": "Smog-Detector-2026", "confirm_password": "Smog-Detector-2026",
        })
        self.assertTrue(get_user_model().objects.filter(email="test@example.com").exists())
        response = self.client.post(reverse("login"), {"email": "test@example.com", "password": "Smog-Detector-2026"})
        self.assertRedirects(response, reverse("account"))

        self.client.post(reverse("toggle_favourite", args=["karachi"]))
        self.assertEqual(self.client.get(reverse("account")).status_code, 200)
        city = City.objects.get(slug="karachi")
        self.client.post(reverse("account"), {"city": city.pk, "aqi_limit": 150})
        self.assertTrue(Alert.objects.filter(city=city, aqi_limit=150).exists())

    def test_account_requires_login(self):
        self.assertEqual(self.client.get(reverse("account")).status_code, 302)
