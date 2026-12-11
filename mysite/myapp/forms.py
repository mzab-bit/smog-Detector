from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from . import ml
from .models import Alert, City, ContactMessage

class AQIEstimatorForm(forms.Form):
    pm25 = forms.DecimalField(
        label="PM2.5 concentration",
        min_value=0,
        max_value=325.4,
        max_digits=5,
        decimal_places=1,
        widget=forms.NumberInput(
            attrs={
                "class": "pm-input",
                "id": "pm25-input",
                "placeholder": "e.g. 35.5",
                "inputmode": "decimal",
                "step": "0.1",
                "aria-describedby": "pm25-help aqi-error",
            }
        ),
    )


class LoginForm(forms.Form):
    email = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )


class SignupForm(forms.Form):
    full_name = forms.CharField(
        label="Full Name",
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    confirm_password = forms.CharField(
        label="Confirm Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        user_model = get_user_model()
        if user_model.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")

        if password and confirm_password and password != confirm_password:
            self.add_error("confirm_password", "Passwords do not match.")

        if password and not self.errors:
            validate_password(password)

        return cleaned_data


class ContactForm(forms.ModelForm):
    class Meta:
        model = ContactMessage
        fields = ("name", "email", "message")
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "placeholder": "Your name"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "placeholder": "you@example.com"}),
            "message": forms.Textarea(attrs={"class": "form-control", "rows": 5, "placeholder": "Write your message"}),
        }


class AlertForm(forms.ModelForm):
    class Meta:
        model = Alert
        fields = ("city", "aqi_limit")
        labels = {"aqi_limit": "Alert me when AQI reaches"}
        widgets = {
            "city": forms.Select(attrs={"class": "form-control"}),
            "aqi_limit": forms.NumberInput(attrs={"class": "form-control", "min": 50, "max": 500, "step": 10}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["city"].queryset = City.objects.filter(is_active=True)
        self.fields["aqi_limit"].initial = 150

    def clean_aqi_limit(self):
        value = self.cleaned_data["aqi_limit"]
        if not 50 <= value <= 500:
            raise ValidationError("Choose a limit between 50 and 500.")
        return value


class PredictForm(forms.Form):
    """Inputs for the AI model (six statistics of one day's PM2.5 readings)."""

    city = forms.ModelChoiceField(
        queryset=City.objects.filter(is_active=True), required=False, empty_label="— No city —",
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ml.FEATURES:
            self.fields[name] = forms.FloatField(
                label=ml.FEATURE_LABELS[name],
                help_text=ml.FEATURE_HELP[name],
                min_value=0,
                max_value=2000,
                widget=forms.NumberInput(attrs={"class": "form-control", "step": "any", "min": 0}),
            )

    def clean(self):
        cleaned = super().clean()
        values = {name: cleaned.get(name) for name in ml.FEATURES}
        if all(v is not None for v in values.values()):
            for error in ml.validate(values):
                self.add_error(None, error)
        return cleaned
