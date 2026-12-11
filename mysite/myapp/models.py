from django.conf import settings
from django.db import models


# ---------------------------------------------------------------------------
# Existing models (kept from the first version of the project)
# ---------------------------------------------------------------------------

class AQISubmission(models.Model):
    pm25 = models.DecimalField(max_digits=5, decimal_places=1)
    aqi_value = models.PositiveSmallIntegerField()
    category = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "AQI submission"
        verbose_name_plural = "AQI submissions"

    def __str__(self):
        return f"PM2.5 {self.pm25} → AQI {self.aqi_value} ({self.category})"


class SignupRecord(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="signup_records",
    )
    full_name = models.CharField(max_length=150)
    email = models.EmailField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "signup record"
        verbose_name_plural = "signup records"

    def __str__(self):
        return f"{self.email} signed up"


class LoginAttempt(models.Model):
    email = models.CharField(max_length=254, blank=True)
    succeeded = models.BooleanField(default=False)
    attempted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-attempted_at",)
        verbose_name = "login attempt"
        verbose_name_plural = "login attempts"

    def __str__(self):
        result = "successful" if self.succeeded else "failed"
        return f"{self.email or 'Unknown email'} - {result}"


# ---------------------------------------------------------------------------
# Smog Detector models (proposal section 10: Database Design)
# ---------------------------------------------------------------------------

class City(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=80, unique=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    aqicn_station = models.CharField(
        max_length=120,
        blank=True,
        help_text="Station name used by the AQICN API, e.g. 'lahore'. Leave blank to use the city name.",
    )
    alert_limit = models.PositiveSmallIntegerField(
        default=200,
        help_text="A warning banner is shown on the website when AQI reaches this value.",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        verbose_name_plural = "cities"

    def __str__(self):
        return self.name

    @property
    def latest_reading(self):
        return self.readings.order_by("-recorded_at").first()


class Reading(models.Model):
    SOURCE_DEMO = "demo"
    SOURCE_API = "aqicn"
    SOURCE_CHOICES = ((SOURCE_DEMO, "Demo (simulated)"), (SOURCE_API, "AQICN API"))

    city = models.ForeignKey(City, on_delete=models.CASCADE, related_name="readings")
    pm25 = models.FloatField(help_text="µg/m³")
    pm10 = models.FloatField(null=True, blank=True, help_text="µg/m³")
    co = models.FloatField(null=True, blank=True, help_text="ppm")
    no2 = models.FloatField(null=True, blank=True, help_text="ppb")
    temperature = models.FloatField(null=True, blank=True, help_text="°C")
    humidity = models.FloatField(null=True, blank=True, help_text="%")
    aqi = models.PositiveSmallIntegerField()
    main_pollutant = models.CharField(max_length=10, default="pm25")
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=SOURCE_DEMO)
    recorded_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ("-recorded_at",)
        constraints = [
            models.UniqueConstraint(fields=("city", "recorded_at"), name="unique_city_reading_time"),
        ]
        indexes = [models.Index(fields=("city", "-recorded_at"))]

    def __str__(self):
        return f"{self.city} AQI {self.aqi} at {self.recorded_at:%Y-%m-%d %H:%M}"


class Favourite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favourites")
    city = models.ForeignKey(City, on_delete=models.CASCADE, related_name="favourited_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("user", "city"), name="unique_favourite")]

    def __str__(self):
        return f"{self.user} ★ {self.city}"


class Alert(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alerts")
    city = models.ForeignKey(City, on_delete=models.CASCADE, related_name="alerts")
    aqi_limit = models.PositiveSmallIntegerField(default=150)
    is_active = models.BooleanField(default=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("city__name",)
        constraints = [models.UniqueConstraint(fields=("user", "city"), name="unique_alert_per_city")]

    def __str__(self):
        return f"{self.user} — {self.city} ≥ {self.aqi_limit}"


class AlertLog(models.Model):
    alert = models.ForeignKey(Alert, on_delete=models.SET_NULL, null=True, related_name="logs")
    email = models.EmailField()
    city_name = models.CharField(max_length=80)
    aqi = models.PositiveSmallIntegerField()
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-sent_at",)

    def __str__(self):
        return f"Alert to {self.email}: {self.city_name} AQI {self.aqi}"


class Prediction(models.Model):
    """Every prediction made by the AI model is logged for review in the admin panel."""

    city = models.ForeignKey(City, on_delete=models.SET_NULL, null=True, blank=True, related_name="predictions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    min_value = models.FloatField()
    max_value = models.FloatField()
    q1 = models.FloatField()
    q3 = models.FloatField()
    stdev = models.FloatField()
    count = models.PositiveSmallIntegerField()
    predicted_pm25 = models.FloatField()
    predicted_aqi = models.PositiveSmallIntegerField()
    category = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"Predicted PM2.5 {self.predicted_pm25:.1f} → AQI {self.predicted_aqi}"


class ContactMessage(models.Model):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    message = models.TextField(max_length=3000)
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.name} <{self.email}>"
