import json

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import aqi as aqi_engine
from . import ml, services
from .forms import AlertForm, AQIEstimatorForm, ContactForm, LoginForm, PredictForm, SignupForm
from .models import Alert, AQISubmission, City, Favourite, LoginAttempt, Prediction, SignupRecord


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _pick_city(request, param="city"):
    slug = request.GET.get(param)
    if slug:
        city = City.objects.filter(slug=slug, is_active=True).first()
        if city:
            return city
    if request.user.is_authenticated:
        fav = request.user.favourites.select_related("city").filter(city__is_active=True).first()
        if fav:
            return fav.city
    return City.objects.filter(slug="lahore").first() or City.objects.filter(is_active=True).first()


def _city_cards():
    cards = []
    for city in City.objects.filter(is_active=True):
        data = services.reading_to_dict(city.latest_reading)
        if data:
            data.update(lat=city.latitude, lng=city.longitude, alert_limit=city.alert_limit)
            cards.append(data)
    return cards


def _ai_estimate(city):
    """Run the AI model on the city's last 24 hourly PM2.5 readings."""
    features = ml.features_from_values(services.last_24h_pm25(city))
    if not features:
        return None
    try:
        result = ml.predict(features)
    except ml.ModelNotAvailable:
        return None
    measured = services.last_24h_pm25(city)
    result["features"] = features
    result["measured_avg"] = round(sum(measured) / len(measured), 1) if measured else None
    return result


def _metrics(latest):
    """Tiles for the dashboard: pollutants (with their AQI sub-index) and weather."""
    if not latest:
        return []
    tiles = []
    for key, label, unit in (("pm25", "PM2.5", "µg/m³"), ("pm10", "PM10", "µg/m³"), ("co", "CO", "ppm"), ("no2", "NO₂", "ppb")):
        value = latest.get(key)
        sub = aqi_engine.sub_index(key, value) if value is not None else None
        level = aqi_engine.level_for(sub or 0)
        tiles.append({"key": key, "label": label, "unit": unit, "value": value, "sub": sub,
                      "pct": aqi_engine.scale_position(sub or 0), "color": level["color"]})
    temp = latest.get("temperature")
    hum = latest.get("humidity")
    tiles.append({"key": "temperature", "label": "Temperature", "unit": "°C", "value": temp, "sub": None,
                  "pct": max(0, min(100, ((temp or 0) + 5) * 2)), "color": "#0ea5e9"})
    tiles.append({"key": "humidity", "label": "Humidity", "unit": "%", "value": int(hum) if hum is not None else None,
                  "sub": None, "pct": hum or 0, "color": "#6366f1"})
    return tiles


def _is_favourite(user, city):
    return user.is_authenticated and Favourite.objects.filter(user=user, city=city).exists()


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@never_cache
def home(request):
    services.ensure_fresh()
    city = _pick_city(request)

    form = AQIEstimatorForm(request.POST if request.method == "POST" else None)
    aqi_result = None
    if request.method == "POST" and form.is_valid():
        pm25 = form.cleaned_data["pm25"]
        aqi_result = aqi_engine.estimate_aqi(pm25)
        if aqi_result is not None:
            AQISubmission.objects.create(pm25=pm25, aqi_value=aqi_result["value"], category=aqi_result["category"])

    latest = services.reading_to_dict(city.latest_reading) if city else None
    level = aqi_engine.level_for(latest["aqi"]) if latest else None
    cards = _city_cards()
    context = {
        "city": city,
        "latest": latest,
        "level": level,
        "levels": aqi_engine.LEVELS,
        "meter_pct": aqi_engine.scale_position(latest["aqi"]) if latest else 0,
        "show_alert": bool(latest and latest["aqi"] >= city.alert_limit),
        "cards": cards,
        "ranked": sorted(cards, key=lambda c: c["aqi"], reverse=True),
        "metrics": _metrics(latest),
        "history_24h": services.history(city, "24h") if city else None,
        "ai": _ai_estimate(city) if city else None,
        "is_favourite": _is_favourite(request.user, city) if city else False,
        "form": form,
        "aqi_result": aqi_result,
    }
    return render(request, "home.html", context)


@never_cache
def history_page(request):
    services.ensure_fresh()
    city = _pick_city(request)
    range_key = request.GET.get("range", "7d")
    if range_key not in services.RANGES:
        range_key = "7d"
    data = services.history(city, range_key)
    return render(request, "history.html", {
        "city": city, "range_key": range_key, "data": data,
        "ranges": [("24h", "24 hours"), ("7d", "7 days"), ("30d", "30 days")],
    })


@never_cache
def compare_page(request):
    services.ensure_fresh()
    all_cities = City.objects.filter(is_active=True)
    chosen = request.GET.getlist("cities") or ["lahore", "karachi", "islamabad"]
    cities = [c for c in all_cities if c.slug in chosen]
    if len(cities) < 2:
        cities = list(all_cities[:2])
    rows = []
    for city in cities:
        latest = services.reading_to_dict(city.latest_reading)
        week = services.history(city, "7d")
        rows.append({"city": city, "latest": latest, "daily": week["daily"], "summary": week["summary"]})
    chart = {
        "labels": rows[0]["daily"] and [d["label"] for d in rows[0]["daily"]] or [],
        "series": [
            {"name": r["city"].name, "values": [d["avg_aqi"] for d in r["daily"]],
             "color": (r["latest"] or {}).get("color", "#64748b")}
            for r in rows
        ],
    }
    return render(request, "compare.html", {
        "all_cities": all_cities, "chosen": [c.slug for c in cities], "rows": rows, "chart": chart,
    })


@never_cache
def map_page(request):
    services.ensure_fresh()
    return render(request, "map.html", {"cards": _city_cards(), "levels": aqi_engine.LEVELS})


@never_cache
def predict_page(request):
    """AI course page: run the trained .pkl model."""
    services.ensure_fresh()
    result = None
    initial = {}
    source_city = None

    if request.method == "GET" and request.GET.get("city"):
        source_city = City.objects.filter(slug=request.GET["city"]).first()
        if source_city:
            features = ml.features_from_values(services.last_24h_pm25(source_city))
            if features:
                initial = dict(features, city=source_city)

    form = PredictForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        values = {name: form.cleaned_data[name] for name in ml.FEATURES}
        try:
            result = ml.predict(values)
        except ml.ModelNotAvailable as exc:
            messages.error(request, str(exc))
        else:
            city = form.cleaned_data.get("city")
            Prediction.objects.create(
                city=city,
                user=request.user if request.user.is_authenticated else None,
                min_value=values["min"], max_value=values["max"], q1=values["q1"], q3=values["q3"],
                stdev=values["stdev"], count=int(values["count"]),
                predicted_pm25=result["pm25"], predicted_aqi=result["aqi"], category=result["level"]["name"],
            )
            if city:
                measured = services.last_24h_pm25(city)
                if measured:
                    result["measured_avg"] = round(sum(measured) / len(measured), 1)
                    result["city"] = city

    try:
        info = ml.model_info()
    except ml.ModelNotAvailable:
        info = None

    return render(request, "predict.html", {
        "form": form,
        "result": result,
        "info": info,
        "source_city": source_city,
        "cities": City.objects.filter(is_active=True),
        "recent": Prediction.objects.select_related("city")[:6],
        "feature_fields": [form[name] for name in ml.FEATURES],
    })


def health_page(request):
    return render(request, "health.html", {"levels": aqi_engine.LEVELS})


def service_page(request):
    return render(request, "service.html")


@never_cache
def contact_page(request):
    form = ContactForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Thank you! Your message has been sent.")
        return redirect("contact")
    return render(request, "contact.html", {"form": form})


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------

@never_cache
def login_page(request):
    form = LoginForm(request.POST or None)
    next_url = request.POST.get("next") or request.GET.get("next") or ""

    if request.method == "POST":
        email = request.POST.get("email", "")[:254]
        user = None
        if form.is_valid():
            user = authenticate(
                request, username=form.cleaned_data["email"].lower(), password=form.cleaned_data["password"]
            )
        LoginAttempt.objects.create(email=email, succeeded=user is not None)

        if user is not None:
            login(request, user)
            messages.success(request, "You are now logged in.")
            if next_url and url_has_allowed_host_and_scheme(next_url, {request.get_host()}):
                return redirect(next_url)
            return redirect("account")
        messages.error(request, "Invalid email or password.")

    return render(request, "login.html", {"form": form, "next": next_url})


@never_cache
def signup_page(request):
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user_model = get_user_model()
        with transaction.atomic():
            full_name = form.cleaned_data["full_name"]
            user = user_model.objects.create_user(
                username=form.cleaned_data["email"],
                email=form.cleaned_data["email"],
                password=form.cleaned_data["password"],
                first_name=full_name[:150],
            )
            SignupRecord.objects.create(user=user, full_name=full_name, email=form.cleaned_data["email"])
        messages.success(request, "Your account has been created. You can now log in.")
        return redirect("login")
    return render(request, "signup.html", {"form": form})


@require_POST
def logout_page(request):
    logout(request)
    messages.success(request, "You have been logged out.")
    return redirect("home")


@login_required
@never_cache
def account_page(request):
    services.ensure_fresh()
    alert_form = AlertForm(request.POST or None)
    if request.method == "POST" and alert_form.is_valid():
        Alert.objects.update_or_create(
            user=request.user,
            city=alert_form.cleaned_data["city"],
            defaults={"aqi_limit": alert_form.cleaned_data["aqi_limit"], "is_active": True},
        )
        services.check_alerts()
        messages.success(request, f"Alert saved for {alert_form.cleaned_data['city']}.")
        return redirect("account")

    favourites = [
        {"city": f.city, "latest": services.reading_to_dict(f.city.latest_reading)}
        for f in request.user.favourites.select_related("city")
    ]
    fav_ids = {f["city"].id for f in favourites}
    return render(request, "account.html", {
        "favourites": favourites,
        "other_cities": City.objects.filter(is_active=True).exclude(id__in=fav_ids),
        "alerts": request.user.alerts.select_related("city"),
        "alert_form": alert_form,
        "predictions": Prediction.objects.filter(user=request.user).select_related("city")[:5],
    })


@login_required
@require_POST
def toggle_favourite(request, slug):
    city = get_object_or_404(City, slug=slug)
    fav = Favourite.objects.filter(user=request.user, city=city).first()
    if fav:
        fav.delete()
        messages.info(request, f"{city.name} removed from favourites.")
    else:
        Favourite.objects.create(user=request.user, city=city)
        messages.success(request, f"{city.name} added to favourites.")
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, {request.get_host()}):
        return redirect(next_url)
    return redirect("account")


@login_required
@require_POST
def alert_action(request, pk):
    alert = get_object_or_404(Alert, pk=pk, user=request.user)
    if request.POST.get("action") == "delete":
        alert.delete()
        messages.info(request, "Alert deleted.")
    else:
        alert.is_active = not alert.is_active
        alert.save(update_fields=["is_active"])
        messages.info(request, "Alert turned " + ("on." if alert.is_active else "off."))
    return redirect("account")


def csrf_failure(request, reason=""):
    if request.path_info in ("/", "/login/", "/signup/", "/contact/", "/predict/"):
        messages.warning(request, "This form expired. Please try again.")
        return redirect(request.path_info)
    return HttpResponseForbidden("CSRF verification failed. Please reload the page and try again.")


# ---------------------------------------------------------------------------
# REST API (JSON)
# ---------------------------------------------------------------------------

def _api_error(message, status=400):
    return JsonResponse({"error": message}, status=status)


@require_GET
def api_index(request):
    base = request.build_absolute_uri("/api/")
    return JsonResponse({
        "name": "Smog Detector API",
        "endpoints": {
            "cities": base + "cities/",
            "latest": base + "cities/<slug>/latest/",
            "history": base + "cities/<slug>/history/?range=24h|7d|30d",
            "predict": base + "predict/?min=&max=&q1=&q3=&stdev=&count=",
            "levels": base + "levels/",
        },
    })


@require_GET
def api_cities(request):
    services.ensure_fresh()
    data = []
    for city in City.objects.filter(is_active=True):
        data.append({
            "name": city.name,
            "slug": city.slug,
            "latitude": city.latitude,
            "longitude": city.longitude,
            "alert_limit": city.alert_limit,
            "latest": services.reading_to_dict(city.latest_reading),
        })
    return JsonResponse({"count": len(data), "cities": data})


@require_GET
def api_city_latest(request, slug):
    services.ensure_fresh()
    city = City.objects.filter(slug=slug, is_active=True).first()
    if not city:
        return _api_error("City not found.", 404)
    latest = services.reading_to_dict(city.latest_reading)
    if not latest:
        return _api_error("No readings yet.", 404)
    latest["alert"] = latest["aqi"] >= city.alert_limit
    latest["alert_limit"] = city.alert_limit
    return JsonResponse(latest)


@require_GET
def api_city_history(request, slug):
    services.ensure_fresh()
    city = City.objects.filter(slug=slug, is_active=True).first()
    if not city:
        return _api_error("City not found.", 404)
    range_key = request.GET.get("range", "24h")
    if range_key not in services.RANGES:
        return _api_error("range must be one of: 24h, 7d, 30d")
    return JsonResponse(services.history(city, range_key))


@require_GET
def api_levels(request):
    return JsonResponse({"levels": aqi_engine.LEVELS})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def api_predict(request):
    """AI model as a web service. Accepts query parameters (GET) or a JSON body (POST)."""
    if request.method == "POST":
        try:
            source = json.loads(request.body or b"{}")
        except ValueError:
            return _api_error("Body must be valid JSON.")
    else:
        source = request.GET
    values = {}
    for name in ml.FEATURES:
        raw = source.get(name)
        if raw in (None, ""):
            values[name] = None
            continue
        try:
            values[name] = float(raw)
        except (TypeError, ValueError):
            return _api_error(f"{name} must be a number.")
    errors = ml.validate(values)
    if errors:
        return JsonResponse({"errors": errors}, status=400)
    try:
        result = ml.predict(values)
    except ml.ModelNotAvailable as exc:
        return _api_error(str(exc), 503)
    return JsonResponse({
        "input": values,
        "predicted_pm25": result["pm25"],
        "aqi": result["aqi"],
        "level": result["level"]["name"],
        "color": result["level"]["color"],
        "advice": result["level"]["advice"],
        "model": "StandardScaler + LinearRegression (lahore_smog_regression_model.pkl)",
    })
