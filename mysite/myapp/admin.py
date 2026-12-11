from django.contrib import admin

from .models import (
    Alert, AlertLog, AQISubmission, City, ContactMessage, Favourite, LoginAttempt,
    Prediction, Reading, SignupRecord,
)


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "latitude", "longitude", "alert_limit", "is_active")
    list_editable = ("alert_limit", "is_active")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


@admin.register(Reading)
class ReadingAdmin(admin.ModelAdmin):
    list_display = ("city", "recorded_at", "aqi", "pm25", "pm10", "temperature", "humidity", "source")
    list_filter = ("city", "source", "recorded_at")
    date_hierarchy = "recorded_at"
    list_select_related = ("city",)


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("user", "city", "aqi_limit", "is_active", "last_sent_at")
    list_filter = ("city", "is_active")
    list_editable = ("aqi_limit", "is_active")
    search_fields = ("user__email",)


@admin.register(AlertLog)
class AlertLogAdmin(admin.ModelAdmin):
    list_display = ("email", "city_name", "aqi", "sent_at")
    list_filter = ("city_name", "sent_at")
    readonly_fields = ("alert", "email", "city_name", "aqi", "sent_at")


@admin.register(Favourite)
class FavouriteAdmin(admin.ModelAdmin):
    list_display = ("user", "city", "created_at")
    list_filter = ("city",)


@admin.register(Prediction)
class PredictionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "city", "user", "predicted_pm25", "predicted_aqi", "category")
    list_filter = ("category", "city")
    readonly_fields = [f.name for f in Prediction._meta.fields]


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "created_at", "is_read")
    list_filter = ("is_read",)
    list_editable = ("is_read",)
    search_fields = ("name", "email", "message")


@admin.register(AQISubmission)
class AQISubmissionAdmin(admin.ModelAdmin):
    list_display = ("pm25", "aqi_value", "category", "created_at")
    list_filter = ("category", "created_at")
    search_fields = ("category",)
    readonly_fields = ("created_at",)


@admin.register(SignupRecord)
class SignupRecordAdmin(admin.ModelAdmin):
    list_display = ("full_name", "email", "created_at")
    list_filter = ("created_at",)
    search_fields = ("full_name", "email")
    readonly_fields = ("user", "full_name", "email", "created_at")


@admin.register(LoginAttempt)
class LoginAttemptAdmin(admin.ModelAdmin):
    list_display = ("email", "succeeded", "attempted_at")
    list_filter = ("succeeded", "attempted_at")
    search_fields = ("email",)
    readonly_fields = ("email", "succeeded", "attempted_at")
